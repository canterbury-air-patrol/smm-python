"""Timeouts and network errors at the Requests boundary."""

from unittest.mock import patch

import pytest
import requests
from responses.matchers import request_kwargs_matcher
from urllib3 import HTTPConnectionPool
from urllib3.exceptions import ReadTimeoutError

from smm_client import SMMConnection
from smm_client.types import SMMGetHTTPError, SMMRequestError, SMMTimeoutError

URL = "https://smm.example.org/map"


def test_default_and_custom_timeout(http, monkeypatch):
    for seconds in (30, 12, 2.5):
        http.get(URL, match=[request_kwargs_matcher({"timeout": seconds})])
    client = SMMConnection(URL, token="example")
    monkeypatch.setattr(SMMConnection, "default_timeout", 12)
    client.get()
    SMMConnection(URL, token="example").get()
    SMMConnection(URL, token="example", timeout=2.5).get()


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan"), True])
def test_invalid_timeout(timeout):
    with pytest.raises(ValueError, match="Timeout"):
        SMMConnection(URL, token="example", timeout=timeout)


def test_timeout_applies_to_login_and_all_requests(http):
    match = [request_kwargs_matcher({"timeout": 4.5})]
    http.get(URL, headers={"Set-Cookie": "csrftoken=initial; Path=/"}, match=match)
    http.post(URL + "/accounts/login/", headers={"Set-Cookie": "sessionid=test; Path=/"}, match=match)
    http.get(URL + "/assets/", json={"assets": []}, match=match)
    http.post(URL + "/assets/", match=match)
    http.delete(URL + "/assets/7/", match=match)
    client = SMMConnection(URL, "sam", "example", timeout=4.5)
    with client.session:
        assert client.get_assets() == []
        client.post("/assets/")
        client.delete("/assets/7/")


@pytest.mark.parametrize("method", ["get", "get_json", "post", "delete"])
@pytest.mark.parametrize(
    "failure",
    [
        requests.ConnectTimeout(),
        requests.ReadTimeout(),
        requests.ConnectionError(ReadTimeoutError(HTTPConnectionPool("smm.example.org"), "/assets/", "timed out")),
    ],
)
def test_timeouts(connection, method, failure):
    with patch.object(connection.session, "send", side_effect=failure), pytest.raises(SMMTimeoutError) as error:
        getattr(connection, method)("/assets/")
    assert isinstance(error.value, SMMRequestError)
    assert error.value.__cause__ is failure


@pytest.mark.parametrize("failure", [requests.ConnectionError("private"), requests.TooManyRedirects("private")])
def test_login_transport_error(failure):
    with patch.object(requests.Session, "send", side_effect=failure), pytest.raises(SMMRequestError) as error:
        SMMConnection(URL, "sam", "example")
    assert error.value.__cause__ is failure
    assert "private" not in str(error.value)
    assert not isinstance(error.value, SMMTimeoutError)


def test_plain_get_http_error(http, connection):
    http.get(URL + "/assets/", status=403)
    with pytest.raises(SMMGetHTTPError) as error:
        connection.get("/assets/")
    assert isinstance(error.value.__cause__, requests.HTTPError)
