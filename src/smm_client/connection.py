# SPDX-FileCopyrightText: 2024-present Canterbury Air Patrol Inc <github@canterburyairpatrol.org>
#
# SPDX-License-Identifier: MIT
"""
Search Management Map Connection Handlers
"""

from __future__ import annotations

from http import HTTPStatus
from math import isfinite
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
from weakref import finalize

import requests
from requests.adapters import HTTPAdapter
from urllib3.exceptions import ReadTimeoutError
from urllib3.util import Retry

from smm_client._logging import LOGGER
from smm_client._responses import decode_json, positive_id, records, require_object
from smm_client.assets import SMMAsset, SMMAssetStatusValue, SMMAssetType
from smm_client.missions import SMMMission, SMMMissionAssetStatusValue
from smm_client.organizations import SMMOrganization
from smm_client.types import (
    SMMAuthenticationError,
    SMMCSRFTokenError,
    SMMDeleteCSRFError,
    SMMDeleteHTTPError,
    SMMGetHTTPError,
    SMMLoginNoSessionError,
    SMMParseError,
    SMMPatchCSRFError,
    SMMPatchHTTPError,
    SMMPostCSRFError,
    SMMPostHTTPError,
    SMMRequestError,
    SMMTimeoutError,
    SMMUnexpectedRedirectError,
)

if TYPE_CHECKING:
    from types import TracebackType


# Retry only transient GET responses. Keep transport errors intact and bound
# the wait even if the server sends a very large Retry-After value.
_GET_RETRIES = Retry(
    total=3,
    connect=0,
    read=False,
    other=0,
    allowed_methods=frozenset({"GET"}),
    status_forcelist=(502, 503, 504),
    backoff_factor=0.5,
    respect_retry_after_header=False,
    raise_on_status=False,
)

_HTTP_ERRORS = {
    "GET": SMMGetHTTPError,
    "POST": SMMPostHTTPError,
    "PATCH": SMMPatchHTTPError,
    "DELETE": SMMDeleteHTTPError,
}


def _parse_redirect_id(resource: str, url: str) -> int:
    try:
        parts = urlsplit(url).path.rstrip("/").split("/")
        if parts[-1].isdecimal() and parts[-2] == resource:
            return positive_id(parts[-1])
        return positive_id(parts[-2])
    except (IndexError, ValueError) as exc:
        LOGGER.error("Invalid creation redirect for %s", resource)
        raise SMMUnexpectedRedirectError(resource, url) from exc


# pylint: disable = R0903
class SMMUser:
    """An SMM user identified by account ID and username."""

    def __init__(self, user_id: int, username: str) -> None:
        self.id = user_id
        self.username = username


class _BearerAuth(requests.auth.AuthBase):
    """Apply the explicit credential even when requests finds a netrc entry."""

    def __init__(self, token: str) -> None:
        self._token = token

    def __call__(self, request: requests.PreparedRequest) -> requests.PreparedRequest:
        request.headers["Authorization"] = f"Bearer {self._token}"
        return request


def _close_session(session: requests.Session) -> None:
    """Release local credentials and pools without making a network request."""
    session.auth = None
    session.cookies.clear()
    session.headers.clear()
    session.close()


class SMMConnection:
    # pylint: disable=R0904
    """An authenticated client for one SMM installation."""

    default_timeout: float = 30.0

    def __init__(
        self,
        url: str,
        username: str | None = None,
        password: str | None = None,
        *,
        token: str | None = None,
        timeout: float | None = None,
    ) -> None:
        # pylint: disable=too-many-arguments
        """Log in with a username and password or send a bearer token on each request.

        Token authentication makes no initial request. Call get_current_token()
        to check the credential and inspect its grant. The timeout in seconds
        applies to connection establishment and read inactivity, including login.
        Omitting it uses SMMConnection.default_timeout.
        """
        if token is None:
            if username is None or password is None:
                raise ValueError("Provide a username and password or an API token")
        elif username is not None or password is not None:
            raise ValueError("Cannot combine an API token with a username or password")
        elif not token or not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError("Expected a nonempty API token without whitespace or control characters")

        self.timeout = self.default_timeout if timeout is None else timeout
        if isinstance(self.timeout, bool) or not isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("Timeout must be a positive, finite number of seconds")

        self.base_url = url.rstrip("/")
        self.username = username
        self.session = requests.Session()
        self._finalize = finalize(self, _close_session, self.session)
        try:
            for scheme in ("https://", "http://"):
                self.session.mount(scheme, HTTPAdapter(max_retries=_GET_RETRIES))
            if token is not None:
                self.session.auth = _BearerAuth(token)
            else:
                self.login(password)
        except Exception:
            self.close()
            raise

    def _ensure_open(self) -> None:
        if not self._finalize.alive:
            raise SMMRequestError("Connection is closed")

    def __enter__(self) -> SMMConnection:  # noqa: PYI034 - typing.Self requires Python 3.11
        self._ensure_open()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc_value: BaseException | None, traceback: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        """Discard local credentials and close the HTTP session. Safe to repeat."""
        self._finalize()

    def logout(self) -> None:
        """Log out a password session on the server and always close locally.

        Bearer tokens are discarded locally without revoking the grant.
        """
        try:
            if self._finalize.alive and self.username is not None and "sessionid" in self.session.cookies:
                self.post("/accounts/logout/")
        finally:
            self.close()

    def verify_connection(self) -> bool:
        """Check authentication without reusing a password or following login redirects."""
        if not self._finalize.alive:
            return False
        token_auth = isinstance(self.session.auth, _BearerAuth)
        if not token_auth and "sessionid" not in self.session.cookies:
            return False
        path = "/tokens/current/" if token_auth else "/mission/list/"
        try:
            response = self._request("GET", path, allow_redirects=False, headers={"Accept": "application/json"})
        except SMMGetHTTPError as exc:
            if exc.status_code in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                return False
            raise
        if response.status_code != HTTPStatus.OK:
            return False
        data = require_object(decode_json(response, path), path, "scope_type" if token_auth else "missions")
        return isinstance(data["scope_type"], str) if token_auth else isinstance(data["missions"], list)

    def _url(self, path: str) -> str:
        """Join a path to the installation URL. Internal paths use a leading slash."""
        return f"{self.base_url}/{path.lstrip('/')}"

    def _request(self, method: str, path: str | None, **kwargs) -> requests.Response:
        """Apply the same timeout and public exception contract to every request."""
        self._ensure_open()
        url = self._url(path) if path is not None else self.base_url
        # Keep URLs, headers, bodies and exception text out of log records.
        LOGGER.debug("Sending %s request", method)
        try:
            response = self.session.request(method, url, timeout=self.timeout, **kwargs)
            LOGGER.debug("%s response status %d", method, response.status_code)
            response.raise_for_status()
        except requests.HTTPError as exc:
            error = _HTTP_ERRORS[method](path or "/", exc)
            LOGGER.error("%s request failed (HTTP status %s)", method, error.status_code)
            raise error from exc
        except requests.RequestException as exc:
            # Requests wraps timeouts while consuming the body in ConnectionError.
            if isinstance(exc, requests.Timeout) or (exc.args and isinstance(exc.args[0], ReadTimeoutError)):
                LOGGER.error("%s request timed out", method)
                raise SMMTimeoutError(f"{method} request timed out after {self.timeout} seconds") from exc
            LOGGER.error("%s request failed (%s)", method, type(exc).__name__)
            raise SMMRequestError(f"{method} request failed ({type(exc).__name__})") from exc
        return response

    def _csrf_headers(self, error: type[SMMPostCSRFError | SMMPatchCSRFError | SMMDeleteCSRFError]) -> dict[str, str]:
        self._ensure_open()
        if isinstance(self.session.auth, _BearerAuth):
            return {}
        if "csrftoken" not in self.session.cookies:
            LOGGER.error("Cannot send request without a CSRF token")
            raise error
        return {"X-CSRFToken": str(self.session.cookies["csrftoken"])}

    def get_current_token(self) -> dict[str, object]:
        """Retrieve the current token's scope, resource IDs, permissions and expiry."""
        return require_object(self.get_json("/tokens/current/"), "token")

    def get(self, path: str | None = None) -> requests.Response:
        """Perform a GET request to the specified path.

        Args:
            path (str, optional): The path to request, relative to the base URL.

        Returns:
            requests.Response: The response from the server.
        """
        return self._request("GET", path or None)

    def get_json(self, path: str) -> object:
        """Perform a GET request and return the parsed JSON response.

        Args:
            path (str): The path to request, relative to the base URL.

        Returns:
            object: The decoded JSON value.

        Raises:
            SMMRequestError: If the request fails or returns non-JSON content.
        """
        response = self._request("GET", path, headers={"Accept": "application/json"})
        return decode_json(response, path)

    def post(self, path: str, data: object = None) -> requests.Response:
        """Perform a POST request to the specified path.

        Args:
            path (str): The path to request, relative to the base URL.
            data (dict, optional): The data to send in the POST request.

        Returns:
            requests.Response: The response from the server.

        Raises:
            SMMRequestError: If the request fails or CSRF token is missing.
        """
        headers = self._csrf_headers(SMMPostCSRFError)
        return self._request("POST", path, headers=headers, data=data)

    def patch(self, path: str, data: dict) -> requests.Response:
        """Send a JSON PATCH to a relative path and return the HTTP response."""
        headers = self._csrf_headers(SMMPatchCSRFError)
        return self._request("PATCH", path, headers=headers, json=data)

    def delete(self, path: str) -> requests.Response:
        """Perform a DELETE request to the specified path.

        Args:
            path (str): The path to request, relative to the base URL.

        Returns:
            requests.Response: The response from the server.

        Raises:
            SMMRequestError: If the request fails or CSRF token is missing.
        """
        headers = self._csrf_headers(SMMDeleteCSRFError)
        return self._request("DELETE", path, headers=headers)

    def login(self, password: str | None = None) -> None:
        """Authenticate again with a supplied password. The password is never stored."""
        self._ensure_open()
        if isinstance(self.session.auth, _BearerAuth):
            if password is not None:
                raise ValueError("Cannot log in with a password on a token connection")
            return
        if password is None:
            raise SMMAuthenticationError("Provide a password to log in again")
        self.session.cookies.clear()
        self.get()
        if "csrftoken" not in self.session.cookies:
            LOGGER.error("Login failed: missing CSRF cookie")
            raise SMMCSRFTokenError
        self.post("/accounts/login/", data={"username": self.username, "password": password})
        if "sessionid" not in self.session.cookies:
            LOGGER.error("Login failed: missing session cookie")
            raise SMMLoginNoSessionError
        LOGGER.info("Login successful")

    def get_assets(self) -> list[SMMAsset]:
        """Retrieve all assets associated with the authenticated user.

        Returns:
            list[SMMAsset]: A list of SMMAsset objects.
        """
        url = "/assets/"
        assets_json = records(self.get_json(url), url, "assets", "id", "name")
        return [SMMAsset(self, asset_json["id"], asset_json["name"]) for asset_json in assets_json]

    def get_missions(self, only: str = "all") -> list[SMMMission]:
        """Retrieve missions the authenticated user is a member of.

        Args:
            only (str): Filter for missions (e.g., 'all', 'active'). Defaults to 'all'.

        Returns:
            list[SMMMission]: A list of SMMMission objects.
        """
        url = f"/mission/list/?only={only}"
        missions_json = records(self.get_json(url), url, "missions", "id", "name")
        return [SMMMission(self, mission_json["id"], mission_json["name"]) for mission_json in missions_json]

    def get_asset_types(self) -> list[SMMAssetType]:
        """Return the available asset types."""
        url = "/assets/assettypes/"
        asset_types_json = records(self.get_json(url), url, "asset_types", "id", "name")
        return [
            SMMAssetType(self, asset_type_json["id"], asset_type_json["name"]) for asset_type_json in asset_types_json
        ]

    def _create_record(self, path: str, data: dict, resource: str, *fields: str) -> dict:
        """Require a server-assigned ID and the fields needed to build the result."""
        response = self.post(path, data)
        try:
            row = response.json()
            result = {key: row[key] for key in fields}
            result["id"] = positive_id(row["id"])
        except (ValueError, KeyError, TypeError) as exc:
            LOGGER.error("Invalid %s creation response", resource)
            raise SMMParseError(resource, exc) from exc
        return result

    def create_asset_status_value(self, name: str, description: str, *, inop: bool) -> SMMAssetStatusValue:
        """Create and return a global asset status value."""
        row = self._create_record(
            "/assets/status/values/",
            {"name": name, "description": description, "inop": inop},
            "asset status value",
            "name",
            "description",
            "inop",
        )
        return SMMAssetStatusValue(row["id"], row["name"], row["description"], inop=row["inop"])

    def get_asset_status_values(self) -> list[SMMAssetStatusValue]:
        """Return the available global asset statuses."""
        url = "/assets/status/values/"
        asset_status_values_json = records(self.get_json(url), url, "values", "id", "name", "description", "inop")
        return [
            SMMAssetStatusValue(
                asset_status_value["id"],
                asset_status_value["name"],
                asset_status_value["description"],
                inop=asset_status_value["inop"],
            )
            for asset_status_value in asset_status_values_json
        ]

    def get_or_create_asset_status_value(self, name: str, description: str, *, inop: bool) -> SMMAssetStatusValue:
        """Find a status by name or create one without changing any existing status."""
        status_values = self.get_asset_status_values()
        for sv in status_values:
            if sv.name == name:
                return sv
        return self.create_asset_status_value(name, description, inop=inop)

    def create_mission_asset_status_value(self, name: str, description: str) -> SMMMissionAssetStatusValue:
        """Create and return a mission assignment status value."""
        row = self._create_record(
            "/mission/asset/status/values/",
            {"name": name, "description": description},
            "mission asset status value",
            "name",
            "description",
        )
        return SMMMissionAssetStatusValue(row["id"], row["name"], row["description"])

    def get_mission_asset_status_values(self) -> list[SMMMissionAssetStatusValue]:
        """Return the available mission assignment statuses."""
        url = "/mission/asset/status/values/"
        mission_asset_status_values_json = records(self.get_json(url), url, "values", "id", "name", "description")
        return [
            SMMMissionAssetStatusValue(
                asset_status_value["id"], asset_status_value["name"], asset_status_value["description"]
            )
            for asset_status_value in mission_asset_status_values_json
        ]

    def get_or_create_mission_asset_status_value(self, name: str, description: str) -> SMMMissionAssetStatusValue:
        """Find a mission status by name or create one with the supplied description."""
        status_values = self.get_mission_asset_status_values()
        for sv in status_values:
            if sv.name == name:
                return sv
        return self.create_mission_asset_status_value(name, description)

    def get_organizations(self, *, all_orgs: bool = False) -> list[SMMOrganization]:
        """Return your organizations or all visible organizations when all_orgs is true."""
        url = "/organization/" if all_orgs else "/organization/?only=mine"
        organizations_json = records(self.get_json(url), url, "organizations", "id", "name")
        return [
            SMMOrganization(self, organization_json["id"], organization_json["name"])
            for organization_json in organizations_json
        ]

    def create_user(self, username: str, password: str) -> SMMUser:
        """Create a regular user with superuser credentials and return the account."""
        row = self._create_record("/api/users/", {"username": username, "password": password}, "user", "username")
        return SMMUser(row["id"], row["username"])

    def create_asset_type(self, asset_type: str, description: str) -> SMMAssetType:
        """Create and return an asset type through the catalog API."""
        row = self._create_record(
            "/assets/types/", {"name": asset_type, "description": description}, "asset type", "name"
        )
        return SMMAssetType(self, row["id"], row["name"])

    def get_or_create_asset_type(self, asset_type: str, description: str) -> SMMAssetType:
        """Return the first type with this name or create it with the supplied description."""
        asset_types = self.get_asset_types()
        for at in asset_types:
            if at.name == asset_type:
                return at
        return self.create_asset_type(asset_type, description)

    def create_asset(self, user: SMMUser, asset: str, asset_type: SMMAssetType) -> SMMAsset:
        """Create and return an asset owned by the specified user."""
        row = self._create_record(
            "/assets/", {"name": asset, "owner": user.id, "asset_type": asset_type.id}, "asset", "name"
        )
        return SMMAsset(self, row["id"], row["name"])

    def create_mission(self, name: str, description: str) -> SMMMission | None:
        """Create a mission and return it when the server supplies an identifier."""
        res = self.post("/mission/new/", {"mission_name": name, "mission_description": description})
        if not HTTPStatus.OK <= res.status_code < HTTPStatus.MULTIPLE_CHOICES:
            LOGGER.error("Unexpected mission creation status %d", res.status_code)
            return None
        if res.history or "Location" in res.headers:
            mission_id = _parse_redirect_id("mission", res.headers.get("Location", res.url))
        elif res.status_code == HTTPStatus.NO_CONTENT or (not res.content and res.status_code != HTTPStatus.OK):
            return None
        elif "application/json" in res.headers.get("Content-Type", ""):
            try:
                mission_id = positive_id(res.json()["id"])
            except (ValueError, KeyError, TypeError) as exc:
                LOGGER.error("Invalid mission creation response")
                raise SMMParseError("mission", exc) from exc
        else:
            mission_id = _parse_redirect_id("mission", res.url)
        LOGGER.info("Mission created")
        return SMMMission(self, mission_id, name)

    def create_organization(self, name: str) -> SMMOrganization:
        """Create and return an organization using a password session."""
        row = self._create_record("/organization/", {"name": name}, "organization", "name")
        return SMMOrganization(self, row["id"], row["name"])

    def get_or_create_organization(self, name: str) -> SMMOrganization:
        """Find a matching organization among your memberships or create one."""
        organizations = self.get_organizations()
        for org in organizations:
            if org.name == name:
                return org
        return self.create_organization(name)
