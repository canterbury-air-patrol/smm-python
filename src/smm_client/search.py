# SPDX-FileCopyrightText: 2024-present Canterbury Air Patrol Inc <github@canterburyairpatrol.org>
#
# SPDX-License-Identifier: MIT
"""
Search Management Map - Search
"""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

from smm_client._responses import decode_json, list_field, require_object
from smm_client.types import SMMMalformedDataError, SMMPoint

if TYPE_CHECKING:
    from smm_client.assets import SMMAsset
    from smm_client.connection import SMMConnection


class SMMSearchData:
    # pylint: disable=R0903
    """
    Data for a specific search
    """

    def __init__(self, geojson):
        feature = require_object(geojson, "search", "id", "properties", "geometry")
        self.id = feature["id"]
        self.properties = require_object(feature["properties"], "search properties")
        geometry = require_object(feature["geometry"], "search geometry", "coordinates")
        coordinates = list_field(geometry, "search geometry", "coordinates")
        try:
            self.coords = [SMMPoint(p[1], p[0]) for p in coordinates]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise SMMMalformedDataError("search coordinates", exc) from exc


def _search_data(data: object, path: str) -> SMMSearchData | None:
    if data == {}:
        return None
    features = list_field(data, path, "features")
    return SMMSearchData(features[0]) if features else None


class SMMSearch:
    """
    Base class for searches
    """

    def __init__(self, connection: SMMConnection, search_id: int):
        self.connection = connection
        self.id = search_id

    def __url_component(self, page: str | None) -> str:
        return f"/search/{self.id}/{page}" if page else f"/search/{self.id}/"

    def get_data(self) -> SMMSearchData | None:
        """
        Get the data for this search
        """
        path = self.__url_component(None)
        return _search_data(self.connection.get_json(path), path)

    def queue(self, asset: SMMAsset | None) -> bool:
        """
        Queue this search for a specific asset, or just for the asset type
        """
        if asset is not None:
            res = self.connection.post(self.__url_component("queue/"), data={"asset": asset.id})
        else:
            res = self.connection.post(self.__url_component("queue/"))
        return res.text == "Success"

    def begin(self, asset: SMMAsset) -> SMMSearchData | None:
        """
        Begin this search with asset
        """
        path = self.__url_component("begin/")
        res = self.connection.post(path, data={"asset_id": asset.id})
        if res.status_code == HTTPStatus.NO_CONTENT or res.text.strip() == "Unavailable":
            return None
        return _search_data(decode_json(res, path), path)

    def finished(self, asset: SMMAsset) -> bool:
        """
        Mark this search as finished/completed by asset
        """
        res = self.connection.post(self.__url_component("finished/"), data={"asset_id": asset.id})
        return res.text == "Completed"
