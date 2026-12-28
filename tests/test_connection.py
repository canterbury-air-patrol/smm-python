"""Exercise authentication at the prepared HTTP request boundary."""
# Use standard-library unittest assertions so the suite runs in the project venv.
# ruff: noqa: PT009, PT027

import unittest
from io import BytesIO
from unittest.mock import patch

import requests

from smm_client import SMMConnection
from smm_client.types import SMMDeleteCSRFError, SMMGetHTTPError, SMMPatchCSRFError, SMMPostCSRFError, SMMPostHTTPError

URL = "https://smm.example.org/map"


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.response = requests.Response()
        self.response.status_code = 200
        patcher = patch.object(requests.Session, "send", autospec=True, return_value=self.response)
        self.send = patcher.start()
        self.addCleanup(patcher.stop)

    def test_url_normalization(self):
        for base in (URL, URL + "/", URL + "///"):
            connection = SMMConnection(base, token="example")
            self.assertEqual(connection.base_url, URL)
            connection.get()
            self.assertEqual(self.send.call_args.args[1].url, URL)
            for prefix in ("", "/", "///"):
                with self.subTest(base=base, prefix=prefix):
                    connection.get(prefix + "mission/list/?only=active")
                    self.assertEqual(self.send.call_args.args[1].url, URL + "/mission/list/?only=active")

    def test_token_requests(self):
        connection = SMMConnection(URL + "/", token="example")
        connection.login()
        self.send.assert_not_called()
        connection.get("assets/")
        self.response.raw = BytesIO(b'{"scope_type":"asset","can_read":false,"can_write":true}')
        self.assertTrue(connection.get_current_token()["can_write"])
        connection.session.cookies.set("csrftoken", "unused")
        connection.post("/assets/1/status/", {"value_id": 2})
        connection.delete("/mission/2/assets/1/")

        requests_sent = [call.args[1] for call in self.send.call_args_list]
        self.assertEqual(
            [(req.method, req.url) for req in requests_sent],
            [
                ("GET", URL + "/assets/"),
                ("GET", URL + "/tokens/current/"),
                ("POST", URL + "/assets/1/status/"),
                ("DELETE", URL + "/mission/2/assets/1/"),
            ],
        )
        self.assertEqual(requests_sent[1].headers["Accept"], "application/json")
        self.assertEqual(requests_sent[2].body, "value_id=2")
        for req in requests_sent:
            self.assertEqual(req.headers["Authorization"], "Bearer example")
            self.assertNotIn("X-CSRFToken", req.headers)

    def test_token_errors_do_not_retry_login(self):
        connection = SMMConnection(URL, token="example")
        self.response.status_code = 401
        with self.assertRaises(SMMGetHTTPError):
            connection.get_current_token()
        self.response.status_code = 403
        with self.assertRaises(SMMPostHTTPError):
            connection.post("/assets/")
        self.assertEqual(self.send.call_count, 2)

    def test_invalid_credentials(self):
        for kwargs in (
            {},
            {"username": "user"},
            {"password": "pass"},
            {"token": ""},
            {"token": " "},
            {"token": "bad\nheader"},
            {"token": "example", "username": "user"},
            {"token": "example", "password": "pass"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SMMConnection(URL, kwargs.get("username"), kwargs.get("password"), token=kwargs.get("token"))
        self.send.assert_not_called()

    def test_password_login_and_csrf(self):
        def login_response(session, request, **_kwargs):
            self.assertNotIn("Authorization", request.headers)
            if request.method == "GET":
                session.cookies.set("csrftoken", "first")
            else:
                self.assertEqual(request.url, URL + "/accounts/login/")
                self.assertEqual(request.headers["X-CSRFToken"], "first")
                self.assertEqual(request.body, "username=user&password=pass")
                session.cookies.set("sessionid", "signed-in")
                session.cookies.set("csrftoken", "second")
            return self.response

        self.send.side_effect = login_response
        connection = SMMConnection(URL, "user", "pass")
        self.send.side_effect = None
        connection.patch("item/", {"admin": False})
        self.assertEqual(self.send.call_args.args[1].headers["X-CSRFToken"], "second")
        connection.delete("item/")
        self.assertEqual(self.send.call_args.args[1].headers["X-CSRFToken"], "second")
        connection.session.cookies.clear()
        with self.assertRaises(SMMPostCSRFError):
            connection.post("item/")
        with self.assertRaises(SMMDeleteCSRFError):
            connection.delete("item/")
        with self.assertRaises(SMMPatchCSRFError):
            connection.patch("item/", {})
