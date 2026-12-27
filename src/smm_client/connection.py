# SPDX-FileCopyrightText: 2024-present Canterbury Air Patrol Inc <github@canterburyairpatrol.org>
#
# SPDX-License-Identifier: MIT
"""
Search Management Map Connection Handlers
"""

from __future__ import annotations

from math import isfinite

import requests
from requests.adapters import HTTPAdapter
from urllib3.exceptions import ReadTimeoutError
from urllib3.util import Retry

from smm_client.assets import SMMAsset, SMMAssetStatusValue, SMMAssetType
from smm_client.missions import SMMMission, SMMMissionAssetStatusValue
from smm_client.organizations import SMMOrganization
from smm_client.types import (
    SMMCSRFTokenError,
    SMMDeleteCSRFError,
    SMMDeleteHTTPError,
    SMMGetHTTPError,
    SMMJSONDecodeError,
    SMMLoginNoSessionError,
    SMMMissingKeyError,
    SMMParseError,
    SMMPostCSRFError,
    SMMPostHTTPError,
    SMMRequestError,
    SMMTimeoutError,
    SMMUnexpectedRedirectError,
)

_MIN_REDIRECT_URL_PARTS = 3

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

_HTTP_ERRORS = {"GET": SMMGetHTTPError, "POST": SMMPostHTTPError, "DELETE": SMMDeleteHTTPError}


def _parse_redirect_id(resource: str, url: str) -> int:
    url_parts = url.split("/")
    if len(url_parts) < _MIN_REDIRECT_URL_PARTS:
        raise SMMUnexpectedRedirectError(resource, url)
    return int(url_parts[-_MIN_REDIRECT_URL_PARTS])


# pylint: disable = R0903
class SMMUser:
    """
    User in Search Management Map
    """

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


class SMMConnection:
    # pylint: disable=R0904
    """
    Manages the connection and authentication to a Search Management Map (SMM) server.
    """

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
        self.password = password
        self.session = requests.Session()
        for scheme in ("https://", "http://"):
            self.session.mount(scheme, HTTPAdapter(max_retries=_GET_RETRIES))
        if token is not None:
            self.session.auth = _BearerAuth(token)
        else:
            self.login()

    def _url(self, path: str) -> str:
        """Join a path to the installation URL. Internal paths use a leading slash."""
        return f"{self.base_url}/{path.lstrip('/')}"

    def _request(
        self, method: str, path: str | None, *, headers: dict[str, str] | None = None, data=None
    ) -> requests.Response:
        """Apply the same timeout and public exception contract to every request."""
        url = self._url(path) if path is not None else self.base_url
        try:
            response = self.session.request(method, url, headers=headers, data=data, timeout=self.timeout)
            response.raise_for_status()
        except requests.HTTPError as exc:
            raise _HTTP_ERRORS[method](path or "/", exc) from exc
        except requests.RequestException as exc:
            # Requests wraps timeouts while consuming the body in ConnectionError.
            if isinstance(exc, requests.Timeout) or (exc.args and isinstance(exc.args[0], ReadTimeoutError)):
                raise SMMTimeoutError(f"{method} request timed out after {self.timeout} seconds") from exc
            raise SMMRequestError(f"{method} request failed ({type(exc).__name__})") from exc
        return response

    def _csrf_headers(self, error: type[SMMPostCSRFError | SMMDeleteCSRFError]) -> dict[str, str]:
        if isinstance(self.session.auth, _BearerAuth):
            return {}
        if "csrftoken" not in self.session.cookies:
            raise error
        return {"X-CSRFToken": str(self.session.cookies["csrftoken"])}

    def get_current_token(self) -> dict:
        """Retrieve the current token's scope, resource IDs, permissions and expiry."""
        return self.get_json("/tokens/current/")

    def get(self, path=None) -> requests.Response:
        """
        Performs a GET request to the specified path.

        Args:
            path (str, optional): The path to request, relative to the base URL.

        Returns:
            requests.Response: The response from the server.
        """
        return self._request("GET", path or None)

    def get_json(self, path: str):
        """
        Performs a GET request and returns the parsed JSON response.

        Args:
            path (str): The path to request, relative to the base URL.

        Returns:
            dict: The parsed JSON response.

        Raises:
            SMMRequestError: If the request fails or returns non-JSON content.
        """
        response = self._request("GET", path, headers={"Accept": "application/json"})
        try:
            return response.json()
        except ValueError as exc:
            raise SMMJSONDecodeError(path, exc) from exc

    def post(self, path: str, data=None) -> requests.Response:
        """
        Performs a POST request to the specified path.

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

    def delete(self, path: str) -> requests.Response:
        """
        Performs a DELETE request to the specified path.

        Args:
            path (str): The path to request, relative to the base URL.

        Returns:
            requests.Response: The response from the server.

        Raises:
            SMMRequestError: If the request fails or CSRF token is missing.
        """
        headers = self._csrf_headers(SMMDeleteCSRFError)
        return self._request("DELETE", path, headers=headers)

    def login(self) -> None:
        """
        Log in again with password credentials. Token connections need no login.
        """
        if isinstance(self.session.auth, _BearerAuth):
            return
        self.get()
        if "csrftoken" not in self.session.cookies:
            raise SMMCSRFTokenError

        self.post("/accounts/login/", data={"username": self.username, "password": self.password})

        # Any non-2xx response is already raised by post() as SMMPostHTTPError.
        # We verify a session cookie was established to confirm authentication succeeded.
        if "sessionid" not in self.session.cookies:
            raise SMMLoginNoSessionError

    def get_assets(self) -> list[SMMAsset]:
        """
        Retrieves all assets associated with the authenticated user.

        Returns:
            list[SMMAsset]: A list of SMMAsset objects.
        """
        data = self.get_json("/assets/")
        if "assets" not in data:
            raise SMMMissingKeyError("/assets/", "assets")
        assets_json = data["assets"]
        return [SMMAsset(self, asset_json["id"], asset_json["name"]) for asset_json in assets_json]

    def get_missions(self, only: str = "all") -> list[SMMMission]:
        """
        Retrieves missions the authenticated user is a member of.

        Args:
            only (str): Filter for missions (e.g., 'all', 'active'). Defaults to 'all'.

        Returns:
            list[SMMMission]: A list of SMMMission objects.
        """
        data = self.get_json(f"/mission/list/?only={only}")
        if "missions" not in data:
            raise SMMMissingKeyError(f"/mission/list/?only={only}", "missions")
        missions_json = data["missions"]
        return [SMMMission(self, mission_json["id"], mission_json["name"]) for mission_json in missions_json]

    def get_asset_types(self) -> list[SMMAssetType]:
        """
        Get all asset types
        """
        data = self.get_json("/assets/assettypes/")
        if "asset_types" not in data:
            raise SMMMissingKeyError("/assets/assettypes/", "asset_types")
        asset_types_json = data["asset_types"]
        return [
            SMMAssetType(self, asset_type_json["id"], asset_type_json["name"]) for asset_type_json in asset_types_json
        ]

    def create_asset_status_value(self, name: str, description: str, *, inop: bool) -> SMMAssetStatusValue:
        """
        Add an asset status value
        """
        result = self.post(
            "/admin/assets/assetstatusvalue/add/",
            {"name": name, "description": description, "inop": inop, "_continue": "Save+and+continue+editing"},
        )
        return SMMAssetStatusValue(_parse_redirect_id("asset status value", result.url), name, description, inop=inop)

    def get_asset_status_values(self) -> list[SMMAssetStatusValue]:
        """
        Get all the asset status values
        """
        data = self.get_json("/assets/status/values/")
        if "values" not in data:
            raise SMMMissingKeyError("/assets/status/values/", "values")
        asset_status_values_json = data["values"]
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
        """
        Get the asset status value that matches this name
        Otherwise create it
        """
        status_values = self.get_asset_status_values()
        for sv in status_values:
            if sv.name == name:
                return sv
        return self.create_asset_status_value(name, description, inop=inop)

    def create_mission_asset_status_value(self, name: str, description: str) -> SMMMissionAssetStatusValue:
        """
        Add a mission asset status value
        """
        result = self.post(
            "/admin/mission/missionassetstatusvalue/add/",
            {"name": name, "description": description, "_continue": "Save+and+continue+editing"},
        )
        return SMMMissionAssetStatusValue(
            _parse_redirect_id("mission asset status value", result.url), name, description
        )

    def get_mission_asset_status_values(self) -> list[SMMMissionAssetStatusValue]:
        """
        Get all the mission asset status values
        """
        data = self.get_json("/mission/asset/status/values/")
        if "values" not in data:
            raise SMMMissingKeyError("/mission/asset/status/values/", "values")
        mission_asset_status_values_json = data["values"]
        return [
            SMMMissionAssetStatusValue(
                asset_status_value["id"], asset_status_value["name"], asset_status_value["description"]
            )
            for asset_status_value in mission_asset_status_values_json
        ]

    def get_or_create_mission_asset_status_value(self, name: str, description: str) -> SMMMissionAssetStatusValue:
        """
        Get the mission asset status value that matches this name
        Otherwise create it
        """
        status_values = self.get_mission_asset_status_values()
        for sv in status_values:
            if sv.name == name:
                return sv
        return self.create_mission_asset_status_value(name, description)

    def get_organizations(self, *, all_orgs=False) -> list[SMMOrganization]:
        """
        Get all Organizations
        """
        url = "/organization/" if all_orgs else "/organization/?only=mine"
        data = self.get_json(url)
        if "organizations" not in data:
            raise SMMMissingKeyError(url, "organizations")
        organizations_json = data["organizations"]
        return [
            SMMOrganization(self, organization_json["id"], organization_json["name"])
            for organization_json in organizations_json
        ]

    def create_user(self, username: str, password: str) -> SMMUser:
        """
        Add a new user to this server
        """
        result = self.post(
            "/admin/auth/user/add/",
            {"username": username, "password1": password, "password2": password, "_save": "Save"},
        )
        return SMMUser(_parse_redirect_id("user", result.url), username)

    def create_asset_type(self, asset_type: str, description: str) -> SMMAssetType:
        """
        Create a new asset type
        """
        result = self.post(
            "/admin/assets/assettype/add/",
            {"name": asset_type, "description": description, "_continue": "Save+and+continue+editing"},
        )
        return SMMAssetType(self, _parse_redirect_id("asset type", result.url), asset_type)

    def get_or_create_asset_type(self, asset_type: str, description: str) -> SMMAssetType:
        """
        Get the asset type that matches this asset type
        Otherwise create it
        """
        asset_types = self.get_asset_types()
        for at in asset_types:
            if at.name == asset_type:
                return at
        return self.create_asset_type(asset_type, description)

    def create_asset(self, user: SMMUser, asset: str, asset_type: SMMAssetType) -> SMMAsset:
        """
        Create a new asset
        """
        result = self.post(
            "/admin/assets/asset/add/",
            {"name": asset, "owner": user.id, "asset_type": asset_type.id, "_continue": "Save+and+continue+editing"},
        )
        return SMMAsset(self, _parse_redirect_id("asset", result.url), asset)

    def create_mission(self, name: str, description: str) -> SMMMission | None:
        """
        Create a new mission
        """
        res = self.post("/mission/new/", {"mission_name": name, "mission_description": description})
        if res.status_code == requests.codes["ok"]:
            return SMMMission(self, _parse_redirect_id("mission", res.url), name)
        return None

    def create_organization(self, name: str) -> SMMOrganization:
        """
        Create a new organization
        """
        res = self.post("/organization/", {"name": name})
        try:
            org_json = res.json()
            return SMMOrganization(self, org_json["id"], org_json["name"])
        except (ValueError, KeyError) as exc:
            raise SMMParseError("organization", exc) from exc

    def get_or_create_organization(self, name: str) -> SMMOrganization:
        """
        Get the organization that matches name
        Will be created if it doesn't already exist
        """
        organizations = self.get_organizations()
        for org in organizations:
            if org.name == name:
                return org
        return self.create_organization(name)
