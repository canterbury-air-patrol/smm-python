# SPDX-FileCopyrightText: 2024-present Canterbury Air Patrol Inc <github@canterburyairpatrol.org>
#
# SPDX-License-Identifier: MIT
"""
Search Management Map - Types
"""

from requests import HTTPError

MIN_LATITUDE = -90.0
MAX_LATITUDE = 90.0
MIN_LONGITUDE = -180.0
MAX_LONGITUDE = 180.0


class LatitudeError(ValueError):
    """
    Class for errors with latitudes
    """

    def __init__(self) -> None:
        super().__init__(f"Latitude out of range ({MIN_LATITUDE}, {MAX_LATITUDE} degrees)")


class LongitudeError(ValueError):
    """
    Class for errors with longitude
    """

    def __init__(self) -> None:
        super().__init__(f"Longitude out of range ({MIN_LONGITUDE}, {MAX_LONGITUDE} degrees)")


class SMMError(Exception):
    """
    Base class for exceptions in this module.
    """


class SMMAuthenticationError(SMMError):
    """
    Exception raised for authentication errors.
    """


class SMMCSRFTokenError(SMMAuthenticationError):
    """
    Exception raised when a CSRF token cannot be obtained from the server.
    """

    def __init__(self) -> None:
        super().__init__("Failed to obtain CSRF token from server")


class SMMLoginNoSessionError(SMMAuthenticationError):
    """
    Exception raised when login succeeds HTTP-wise but no session ID is received.
    """

    def __init__(self) -> None:
        super().__init__("Login failed: No session ID received")


class SMMRequestError(SMMError):
    """
    Exception raised for errors during a request to the SMM server.
    """


class SMMTimeoutError(SMMRequestError):
    """The server connection or response exceeded the configured timeout."""


class _SMMHTTPError(SMMRequestError):
    """Report only the method and status. Server reason phrases can echo request data."""

    method: str

    def __init__(self, path: str, exc: Exception) -> None:
        del path  # Keep the constructor signature without retaining request URLs.
        self.status_code = exc.response.status_code if isinstance(exc, HTTPError) and exc.response is not None else None
        status = f" (status {self.status_code})" if self.status_code is not None else ""
        super().__init__(f"HTTP error during {self.method}{status}")


class SMMGetHTTPError(_SMMHTTPError):
    """
    Exception raised when an HTTP GET request fails.
    """

    method = "GET"


class SMMJSONDecodeError(SMMRequestError):
    """
    Exception raised when a JSON response cannot be decoded.
    """

    def __init__(self, path: str, exc: Exception) -> None:
        del path, exc  # Neither the URL nor the decoder message belongs in diagnostics.
        super().__init__("Failed to decode JSON response")


class SMMPostCSRFError(SMMRequestError):
    """
    Exception raised when a POST request cannot be made due to a missing CSRF token.
    """

    def __init__(self) -> None:
        super().__init__("Cannot perform POST request: Missing CSRF token. Are you logged in?")


class SMMPostHTTPError(_SMMHTTPError):
    """
    Exception raised when an HTTP POST request fails.
    """

    method = "POST"


class SMMPatchHTTPError(_SMMHTTPError):
    """An HTTP PATCH request failed."""

    method = "PATCH"


class SMMPatchCSRFError(SMMRequestError):
    """A PATCH request requires a CSRF cookie for session authentication."""

    def __init__(self) -> None:
        super().__init__("Cannot perform PATCH request: Missing CSRF token. Are you logged in?")


class SMMDeleteCSRFError(SMMRequestError):
    """
    Exception raised when a DELETE request cannot be made due to a missing CSRF token.
    """

    def __init__(self) -> None:
        super().__init__("Cannot perform DELETE request: Missing CSRF token. Are you logged in?")


class SMMDeleteHTTPError(_SMMHTTPError):
    """
    Exception raised when an HTTP DELETE request fails.
    """

    method = "DELETE"


class SMMMissingKeyError(SMMRequestError):
    """
    Exception raised when an expected key is missing from a JSON response.
    """

    def __init__(self, path: str, key: str) -> None:
        super().__init__(f"Unexpected response format: missing {key!r} key")
        self.path = path
        self.key = key


class SMMUnexpectedRedirectError(SMMRequestError):
    """
    Exception raised when a resource creation returns an unexpected redirect URL.
    """

    def __init__(self, resource: str, url: str) -> None:
        super().__init__(f"Unexpected redirect URL after creating {resource}")
        self.resource = resource
        self.url = url


class SMMParseError(SMMRequestError):
    """
    Exception raised when a server response cannot be parsed.
    """

    def __init__(self, resource: str, exc: Exception) -> None:
        super().__init__(f"Failed to parse {resource} creation response ({type(exc).__name__})")
        self.resource = resource


class SMMMalformedDataError(SMMRequestError):
    """
    Exception raised when data received from the server is malformed.
    """

    def __init__(self, resource: str, exc: Exception) -> None:
        label = "response" if "/" in resource or "?" in resource else resource
        super().__init__(f"Malformed {label} data ({type(exc).__name__})")
        self.resource = resource


class SMMPoint:
    # pylint: disable=R0903
    """
    Latitude/Longitude combination
    """

    _lat: float
    _lng: float

    def __init__(self, latitude: float, longitude: float) -> None:
        self.lat = latitude
        self.lng = longitude

    def __set_lat(self, lat: float) -> None:
        if lat < MIN_LATITUDE or lat > MAX_LATITUDE:
            raise LatitudeError
        self._lat = lat

    def __get_lat(self) -> float:
        """
        Get the latitude
        """
        return self._lat

    def __set_lng(self, lng: float) -> None:
        if lng < MIN_LONGITUDE or lng > MAX_LONGITUDE:
            raise LongitudeError
        self._lng = lng

    def __get_lng(self) -> float:
        return self._lng

    lat = property(__get_lat, __set_lat)
    latitude = property(__get_lat, __set_lat)
    lng = property(__get_lng, __set_lng)
    longitude = property(__get_lng, __set_lng)
