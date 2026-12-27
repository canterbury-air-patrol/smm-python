"""Timeouts and network errors at the Requests boundary."""

from io import BytesIO
from unittest.mock import call, patch

import pytest
import requests
from responses.matchers import request_kwargs_matcher
from urllib3 import HTTPConnectionPool, HTTPResponse
from urllib3.exceptions import ReadTimeoutError

from smm_client import SMMConnection
from smm_client.types import SMMDeleteHTTPError, SMMGetHTTPError, SMMPostHTTPError, SMMRequestError, SMMTimeoutError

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


def test_transient_get_retries_with_exponential_backoff():
    # Mock below urllib3 so the real adapter runs its retry and sleep logic.
    replies = [
        HTTPResponse(status=status, body=BytesIO(b'{"assets": []}'), preload_content=False)
        for status in (502, 503, 504, 200)
    ]
    client = SMMConnection("http://smm.example.org", token="example")
    client.session.trust_env = False
    with (
        client.session,
        patch.object(HTTPConnectionPool, "_make_request", side_effect=replies) as send,
        patch("time.sleep") as sleep,
    ):
        assert client.get_assets() == []
        assert send.call_count == 4
        assert sleep.call_args_list == [call(1), call(2)]


def test_retry_exhaustion_preserves_http_error(connection, http):
    http.get(URL + "/assets/", status=503)
    with pytest.raises(SMMGetHTTPError) as error:
        connection.get_json("assets/")
    assert len(http.calls) == 4
    assert isinstance(error.value.__cause__, requests.HTTPError)
    assert error.value.__cause__.response.status_code == 503


@pytest.mark.parametrize(
    ("method", "status", "error"),
    [
        ("get", 429, SMMGetHTTPError),
        ("get", 500, SMMGetHTTPError),
        ("post", 503, SMMPostHTTPError),
        ("delete", 504, SMMDeleteHTTPError),
    ],
)
def test_no_retry_for_writes_or_unlisted_statuses(connection, http, method, status, error):
    http.add(method.upper(), URL + "/assets/", status=status, headers={"Retry-After": "120"})
    with pytest.raises(error):
        getattr(connection, method)("assets/")
    assert len(http.calls) == 1
