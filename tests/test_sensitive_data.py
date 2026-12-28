"""Check both formatted diagnostics and arguments retained by logging handlers."""

import logging

import pytest

from smm_client import SMMConnection
from smm_client.types import (
    SMMDeleteHTTPError,
    SMMGetHTTPError,
    SMMJSONDecodeError,
    SMMPatchHTTPError,
    SMMPostHTTPError,
    SMMUnexpectedRedirectError,
)

URL = "https://smm.example.org/map"


def test_password_session_logs_omit_credentials(http, caplog):
    caplog.set_level(logging.DEBUG, logger="smm_client")
    http.get(URL, headers={"Set-Cookie": "csrftoken=csrf-secret; Path=/"})
    http.post(URL + "/accounts/login/", headers={"Set-Cookie": "sessionid=session-secret; Path=/"})
    http.post(URL + "/api/users/", status=403, body="private-response")
    with SMMConnection(URL, "private-username", "login-secret") as client, pytest.raises(SMMPostHTTPError) as error:
        client.create_user("new-user", "form-secret")
    records = [record for record in caplog.records if record.name.startswith("smm_client")]
    assert any("POST" in record.getMessage() for record in records)
    diagnostics = str(error.value) + repr([vars(record) for record in records])
    for secret in (
        "private-username",
        "login-secret",
        "csrf-secret",
        "session-secret",
        "new-user",
        "form-secret",
        "private-response",
    ):
        assert secret not in diagnostics


@pytest.mark.parametrize(
    ("method", "error_type"),
    [
        ("get", SMMGetHTTPError),
        ("post", SMMPostHTTPError),
        ("patch", SMMPatchHTTPError),
        ("delete", SMMDeleteHTTPError),
    ],
)
def test_http_diagnostics_omit_request_data(http, caplog, method, error_type):
    caplog.set_level(logging.DEBUG, logger="smm_client")
    path = "/assets/?token=query-secret"
    http.add(method.upper(), URL + path, status=403)
    with SMMConnection(URL, token="bearer-secret") as client:
        client.session.headers["X-API-Key"] = "header-secret"
        args: tuple[object, ...] = (path, {}) if method == "patch" else (path,)
        with pytest.raises(error_type) as error:
            getattr(client, method)(*args)
    records = [record for record in caplog.records if record.name.startswith("smm_client")]
    assert any("403" in record.getMessage() for record in records)
    assert "403" in str(error.value)
    diagnostics = str(error.value) + repr([vars(record) for record in records])
    for secret in ("query-secret", "bearer-secret", "header-secret"):
        assert secret not in diagnostics


def test_parsing_errors_omit_urls(connection, http):
    path = "/assets/?password=query-secret"
    http.get(URL + path, body="private-body")
    with pytest.raises(SMMJSONDecodeError) as error:
        connection.get_json(path)
    assert "query-secret" not in str(error.value)
    assert "private-body" not in str(error.value)
    target = URL + "/accounts/login/?next=private-target"
    http.post(URL + "/mission/new/", status=302, headers={"Location": target})
    http.get(target)
    with pytest.raises(SMMUnexpectedRedirectError) as redirect:
        connection.create_mission("team", "example")
    assert "private-target" not in str(redirect.value)
