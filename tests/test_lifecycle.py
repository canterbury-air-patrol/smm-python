"""Connection lifetime and authentication checks."""

import gc
import weakref
from unittest.mock import patch

import pytest
import requests
from responses.matchers import header_matcher, urlencoded_params_matcher

from smm_client import SMMConnection
from smm_client.types import (
    SMMAuthenticationError,
    SMMGetHTTPError,
    SMMLoginNoSessionError,
    SMMPostHTTPError,
    SMMRequestError,
    SMMTimeoutError,
)

URL = "https://smm.example.org/map"


def login_routes(http, password="example"):
    http.get(URL, headers={"Set-Cookie": "csrftoken=csrf; Path=/"})
    http.post(
        URL + "/accounts/login/",
        headers={"Set-Cookie": "sessionid=session; Path=/"},
        match=[urlencoded_params_matcher({"username": "sam", "password": password})],
    )


def test_context_cleanup_on_error(http):
    login_routes(http)
    client = SMMConnection(URL, "sam", "example")
    with patch.object(client.session, "close", wraps=client.session.close) as close:
        with pytest.raises(RuntimeError, match="inside"), client:
            raise RuntimeError("inside")
        client.close()
        client.logout()
        close.assert_called_once()
    assert not client.session.cookies
    assert not client.verify_connection()
    assert len(http.calls) == 2


def test_token_cleanup_and_reuse(http):
    with SMMConnection(URL, token="example") as client:
        client.session.headers["Authorization"] = "Bearer example"
        client.session.cookies.set("sessionid", "unused")
        with pytest.raises(ValueError, match="token"):
            client.login("example")
        client.logout()
    assert client.session.auth is None
    assert not client.session.headers
    assert not client.session.cookies
    for method in (client.get, client.post, client.delete):
        with pytest.raises(SMMRequestError, match="closed"):
            method("/assets/")
    with pytest.raises(SMMRequestError, match="closed"), client:
        pytest.fail("Reopened a closed connection")
    assert not http.calls


def test_finalizer_closes_session():
    client = SMMConnection(URL, token="example")
    ref = weakref.ref(client)
    session = client.session
    with patch.object(session, "close", wraps=session.close) as close:
        del client
        gc.collect()
        assert ref() is None
        assert session.auth is None
        close.assert_called_once()


def test_failed_login_closes_session(http):
    http.get(URL, headers={"Set-Cookie": "csrftoken=csrf; Path=/"})
    http.post(URL + "/accounts/login/")
    with patch.object(requests.Session, "close", autospec=True) as close, pytest.raises(SMMLoginNoSessionError):
        SMMConnection(URL, "sam", "example")
    close.assert_called_once()
    assert not close.call_args.args[0].cookies


def test_explicit_reauthentication(http):
    login_routes(http)
    with SMMConnection(URL, "sam", "example") as client:
        assert not hasattr(client, "password")
        with pytest.raises(SMMAuthenticationError):
            client.login()
        login_routes(http, "updated")
        client.login("updated")
        assert "Cookie" not in http.calls[2].request.headers
        assert not hasattr(client, "password")


@pytest.mark.parametrize("status", [204, 403])
def test_password_logout(http, status):
    login_routes(http)
    http.post(URL + "/accounts/logout/", status=status, match=[header_matcher({"X-CSRFToken": "csrf"})])
    client = SMMConnection(URL, "sam", "example")
    if status == 403:
        with pytest.raises(SMMPostHTTPError):
            client.logout()
    else:
        client.logout()
    assert not client.session.cookies
    assert not client.verify_connection()
    client.logout()
    assert len(http.calls) == 3


def test_verify_session(http):
    login_routes(http)
    path = URL + "/mission/list/"
    http.get(path, json={"missions": []})
    http.get(path, status=302, headers={"Location": "/accounts/login/"})
    with SMMConnection(URL, "sam", "example") as client:
        assert client.verify_connection()
        assert not client.verify_connection()
        client.session.cookies.clear()
        assert not client.verify_connection()
    assert len(http.calls) == 4


def test_verify_token(connection, http):
    path = URL + "/tokens/current/"
    http.get(path, json={"scope_type": "asset", "can_read": False, "can_write": True})
    http.get(path, status=401)
    http.get(path, status=403)
    http.get(path, status=500)
    http.get(path, body=requests.ReadTimeout())
    assert connection.verify_connection()
    assert not connection.verify_connection()
    assert not connection.verify_connection()
    with pytest.raises(SMMGetHTTPError):
        connection.verify_connection()
    with pytest.raises(SMMTimeoutError):
        connection.verify_connection()
