# SPDX-FileCopyrightText: 2024-present Canterbury Air Patrol Inc <github@canterburyairpatrol.org>
#
# SPDX-License-Identifier: MIT
"""
Search Management Map - Search
"""

from __future__ import annotations

from http import HTTPStatus
from math import isfinite
from typing import TYPE_CHECKING

from smm_client._logging import LOGGER
from smm_client._responses import decode_json, list_field, require_object, succeeded
from smm_client.types import SMMMalformedDataError, SMMPoint

if TYPE_CHECKING:
    from collections.abc import Iterator

    from smm_client.assets import SMMAsset
    from smm_client.connection import SMMConnection


_PART_TYPES = {
    "MultiPoint": "Point",
    "LineString": "Point",
    "MultiLineString": "LineString",
    "Polygon": "LinearRing",
    "LinearRing": "Point",
    "MultiPolygon": "Polygon",
}
_GEOMETRY_TYPES = {"Point", *_PART_TYPES} - {"LinearRing"}
_MIN_POSITION_LENGTH = 2
_MIN_LINE_LENGTH = 2
_MIN_RING_LENGTH = 4


def _points(kind: str, coordinates: object) -> Iterator[SMMPoint]:
    """Visit positions in GeoJSON order, descending only as far as the declared type permits."""
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("Expected a nonempty coordinate array")
    if kind == "Point":
        if len(coordinates) < _MIN_POSITION_LENGTH or not all(
            isinstance(n, (float, int)) and not isinstance(n, bool) and isfinite(n) for n in coordinates
        ):
            raise ValueError("Expected a position with numeric longitude and latitude")
        yield SMMPoint(coordinates[1], coordinates[0])
        return

    if kind == "LineString" and len(coordinates) < _MIN_LINE_LENGTH:
        raise ValueError("A line needs at least two positions")
    if kind == "LinearRing" and (len(coordinates) < _MIN_RING_LENGTH or coordinates[0] != coordinates[-1]):
        raise ValueError("A polygon ring needs at least four positions and must be closed")
    for part in coordinates:
        yield from _points(_PART_TYPES[kind], part)


class SMMSearchData:
    # pylint: disable=R0903
    """Search feature with flat SMMPoint coordinates and the original GeoJSON geometry."""

    def __init__(self, geojson: dict) -> None:
        feature = require_object(geojson, "search", "id", "properties", "geometry")
        self.id = feature["id"]
        self.properties = require_object(feature["properties"], "search properties")
        self.raw_geometry = require_object(feature["geometry"], "search geometry", "type", "coordinates")
        self.geometry_type: str = self.raw_geometry["type"]
        if not isinstance(self.geometry_type, str) or self.geometry_type not in _GEOMETRY_TYPES:
            LOGGER.error("Unsupported search geometry")
            raise SMMMalformedDataError("search geometry", ValueError("Unsupported GeoJSON geometry type"))
        try:
            self.coords = list(_points(self.geometry_type, self.raw_geometry["coordinates"]))
        except (ValueError, OverflowError) as exc:
            LOGGER.error("Invalid search coordinates")
            raise SMMMalformedDataError("search coordinates", exc) from exc


def _search_data(data: object, path: str) -> SMMSearchData | None:
    if data == {}:
        return None
    features = list_field(data, path, "features")
    return SMMSearchData(features[0]) if features else None


class SMMSearch:
    """A search that can be queued, started and completed by an asset."""

    def __init__(self, connection: SMMConnection, search_id: int) -> None:
        self.connection = connection
        self.id = search_id

    def __url_component(self, page: str | None) -> str:
        return f"/search/{self.id}/{page}" if page else f"/search/{self.id}/"

    def get_data(self) -> SMMSearchData | None:
        """Return the first search feature or None when there are no features."""
        path = self.__url_component(None)
        return _search_data(self.connection.get_json(path), path)

    def queue(self, asset: SMMAsset | None) -> bool:
        """Queue this search for an asset or its type and return whether the request succeeded."""
        if asset is not None:
            res = self.connection.post(self.__url_component("queue/"), data={"asset": asset.id})
        else:
            res = self.connection.post(self.__url_component("queue/"))
        return succeeded(res)

    def begin(self, asset: SMMAsset) -> SMMSearchData | None:
        """Start the search and return its first feature, or None when unavailable."""
        path = self.__url_component("begin/")
        res = self.connection.post(path, data={"asset_id": asset.id})
        if res.status_code == HTTPStatus.NO_CONTENT or res.text.strip() == "Unavailable":
            return None
        return _search_data(decode_json(res, path), path)

    def finished(self, asset: SMMAsset) -> bool:
        """Mark this search complete for the asset and return whether the request succeeded."""
        res = self.connection.post(self.__url_component("finished/"), data={"asset_id": asset.id})
        return succeeded(res)
