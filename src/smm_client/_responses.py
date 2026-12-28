"""Validate the containers and fields used by resource parsers."""

from http import HTTPStatus
from urllib.parse import urlsplit

from requests import Response

from smm_client._logging import LOGGER
from smm_client.types import SMMJSONDecodeError, SMMMalformedDataError, SMMMissingKeyError


def succeeded(response: Response) -> bool:
    """Accept final 2xx responses except redirects to the login form."""
    if not HTTPStatus.OK <= response.status_code < HTTPStatus.MULTIPLE_CHOICES:
        return False
    return not (response.history and urlsplit(response.url).path.rstrip("/").endswith("/accounts/login"))


def decode_json(response: Response, path: str):
    """Wrap invalid JSON consistently for GET and POST responses."""
    try:
        return response.json()
    except ValueError as exc:
        LOGGER.error("Invalid JSON response")
        raise SMMJSONDecodeError(path, exc) from exc


def require_object(value: object, resource: str, *fields: str) -> dict:
    """Require an object with the fields needed to construct a resource."""
    if not isinstance(value, dict):
        LOGGER.error("Expected an object in the response")
        raise SMMMalformedDataError(resource, TypeError("expected an object"))
    for field in fields:
        if field not in value:
            LOGGER.error("Missing field in response record")
            raise SMMMalformedDataError(resource, KeyError(field))
    return value


def list_field(data: object, path: str, key: str) -> list:
    """Distinguish an absent collection from one with an invalid shape."""
    obj = require_object(data, path)
    if key not in obj:
        LOGGER.error("Missing response collection")
        raise SMMMissingKeyError(path, key)
    items = obj[key]
    if not isinstance(items, list):
        LOGGER.error("Expected a list in the response")
        raise SMMMalformedDataError(path, TypeError(f"expected a list for {key}"))
    return items


def records(data: object, path: str, key: str, *fields: str) -> list[dict]:
    """Validate every row before returning a resource collection."""
    return [require_object(item, key, *fields) for item in list_field(data, path, key)]


def positive_id(value: object) -> int:
    """Normalize numeric strings from Django's GeoJSON serializer and URL paths."""
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError("Expected a positive integer ID")
    return value
