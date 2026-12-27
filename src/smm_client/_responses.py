"""Validate the containers and fields used by resource parsers."""

from smm_client.types import SMMMalformedDataError, SMMMissingKeyError


def require_object(value: object, resource: str, *fields: str) -> dict:
    """Require an object with the fields needed to construct a resource."""
    if not isinstance(value, dict):
        raise SMMMalformedDataError(resource, TypeError("expected an object"))
    for field in fields:
        if field not in value:
            raise SMMMalformedDataError(resource, KeyError(field))
    return value


def list_field(data: object, path: str, key: str) -> list:
    """Distinguish an absent collection from one with an invalid shape."""
    obj = require_object(data, path)
    if key not in obj:
        raise SMMMissingKeyError(path, key)
    items = obj[key]
    if not isinstance(items, list):
        raise SMMMalformedDataError(path, TypeError(f"expected a list for {key}"))
    return items


def records(data: object, path: str, key: str, *fields: str) -> list[dict]:
    """Validate every row before returning a resource collection."""
    return [require_object(item, key, *fields) for item in list_field(data, path, key)]
