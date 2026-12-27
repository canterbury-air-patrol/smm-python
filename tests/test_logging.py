"""Library logging should be configurable, useful and free of request data."""

import logging

import pytest
import requests

from smm_client import SMMConnection
from smm_client.types import (
    SMMGetHTTPError,
    SMMJSONDecodeError,
    SMMLoginNoSessionError,
    SMMMissingKeyError,
    SMMRequestError,
    SMMTimeoutError,
    SMMUnexpectedRedirectError,
)

URL = "https://smm.example.org/map"


def client_records(caplog):
    return [record for record in caplog.records if record.name == "smm_client"]


def test_info_after_successful_login_and_mission_creation(http, caplog):
    caplog.set_level(logging.INFO, logger="smm_client")
    http.get(URL, headers={"Set-Cookie": "csrftoken=private; Path=/"})
    http.post(URL + "/accounts/login/", headers={"Set-Cookie": "sessionid=private; Path=/"})
    target = URL + "/mission/42/details/"
    http.post(URL + "/mission/new/", status=302, headers={"Location": target})
    http.get(target)
    with SMMConnection(URL, "private-user", "private-password") as client:
        client.create_mission("private-name", "private-description")
    records = client_records(caplog)
    assert [(record.levelno, record.getMessage()) for record in records] == [
        (logging.INFO, "Login successful"),
        (logging.INFO, "Mission created"),
    ]
    assert "private" not in repr([vars(record) for record in records])


def test_no_success_logs_for_failed_actions(connection, http, caplog):
    caplog.set_level(logging.INFO, logger="smm_client")
    http.get(URL, headers={"Set-Cookie": "csrftoken=private; Path=/"})
    http.post(URL + "/accounts/login/")
    with pytest.raises(SMMLoginNoSessionError):
        SMMConnection(URL, "user", "private")
    http.post(URL + "/mission/new/")
    with pytest.raises(SMMUnexpectedRedirectError):
        connection.create_mission("private", "private")
    assert [r.levelno for r in client_records(caplog)] == [logging.ERROR, logging.ERROR]


@pytest.mark.parametrize(
    ("reply", "error", "detail"),
    [
        ({"status": 503}, SMMGetHTTPError, "503"),
        ({"body": requests.ReadTimeout("private")}, SMMTimeoutError, "timed out"),
        ({"body": requests.ConnectionError("private")}, SMMRequestError, "connection"),
        ({"body": "private"}, SMMJSONDecodeError, "json"),
        ({"json": {"private": 1}}, SMMMissingKeyError, "missing"),
    ],
)
def test_request_failure_logged_once(connection, http, caplog, reply, error, detail):
    caplog.set_level(logging.ERROR, logger="smm_client")
    http.get(URL + "/assets/", **reply)
    with pytest.raises(error):
        connection.get_assets()
    (record,) = client_records(caplog)
    assert record.levelno == logging.ERROR
    assert detail in record.getMessage().lower()
    assert record.exc_info is None
    assert "private" not in repr(vars(record))


def test_disable_client_logging(connection, http, caplog, monkeypatch):
    logger = logging.getLogger("smm_client")
    caplog.set_level(logging.DEBUG, logger=logger.name)
    monkeypatch.setattr(logger, "disabled", True)
    http.get(URL + "/assets/", status=403)
    with pytest.raises(SMMGetHTTPError):
        connection.get_assets()
    assert not client_records(caplog)
