# SPDX-FileCopyrightText: 2024-present Canterbury Air Patrol Inc <github@canterburyairpatrol.org>
#
# SPDX-License-Identifier: MIT
"""
Search Management Map - Assets
"""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from smm_client._logging import LOGGER
from smm_client._responses import decode_json, positive_id, require_object
from smm_client.search import SMMSearch
from smm_client.types import SMMMalformedDataError, SMMPoint

if TYPE_CHECKING:
    from smm_client.connection import SMMConnection


class SMMAssetStatusValue:
    # pylint: disable=R0903
    """A selectable asset status and whether it marks an asset inoperative."""

    def __init__(self, value_id: int, name: str, description: str, *, inop: bool) -> None:
        self.id = value_id
        self.name = name
        self.inop = inop
        self.description = description

    def __str__(self) -> str:
        return f"{self.name} ({self.id}) - {'Inop' if self.inop else 'Op'}: {self.description}"


class SMMAssetStatus:
    # pylint: disable=R0903
    """The current status, effective time and notes for an asset."""

    def __init__(self, asset: SMMAsset, data: dict) -> None:
        self.asset = asset
        try:
            self.status = data["status"]
            self.inop = data["inop"]
            self.since = data["since"]
            self.notes = data["notes"]
        except (KeyError, TypeError) as exc:
            LOGGER.error("Invalid asset status response")
            raise SMMMalformedDataError("asset status", exc) from exc

    def __str__(self) -> str:
        return f"Status of {self.asset.name} is '{self.status}' since {self.since}: {self.notes}"


class SMMAssetCommand:
    # pylint: disable=R0903, R0902
    """An issued command with its optional position and recorded response."""

    def __init__(self, asset: SMMAsset, data: dict) -> None:
        self.asset = asset
        try:
            self.id = data["id"]
            self.issued = data["issued"]
            self.issued_by = data["issued_by"]
            self.command = data["action_txt"]
            if "latitude" in data or "longitude" in data:
                self.position = SMMPoint(data["latitude"], data["longitude"])
            self.reason = data["reason"]
            self.responded_by = data["response"]["by"]
            self.response_type = data["response"]["type"]
            self.response_message = data["response"]["message"]
        except (KeyError, TypeError, ValueError) as exc:
            LOGGER.error("Invalid asset command response")
            raise SMMMalformedDataError("asset command", exc) from exc

    def __str__(self) -> str:
        return f"Command '{self.command}' issued to {self.asset.name} at {self.issued}: {self.reason}"


class SMMAsset:
    # pylint: disable=R0903
    """An asset that can report telemetry, receive commands and perform searches."""

    def __init__(self, connection: SMMConnection, asset_id: int, name: str) -> None:
        self.connection = connection
        self.id = asset_id
        self.name = name

    def __url_component(self, page: str) -> str:
        return f"/assets/{self.id}/{page}"

    def get_status(self) -> SMMAssetStatus | None:
        """Retrieve the current status of this asset from the SMM server.

        Returns:
            SMMAssetStatus: The current status object, or None if no status is found.
        """
        data = require_object(self.connection.get_json(self.__url_component("status/")), "asset status")
        return SMMAssetStatus(self, data) if data else None

    def set_status(self, status: str, notes: str) -> None:
        """Update the status of this asset on the SMM server.

        Args:
            status (str): The status value ID to set.
            notes (str): Additional notes for this status update.
        """
        self.connection.post(
            self.__url_component("status/"),
            data={
                "value_id": status,
                "notes": notes,
            },
        )

    def get_command(self) -> SMMAssetCommand | None:
        """Retrieve the command currently assigned to this asset.

        Returns:
            SMMAssetCommand: The active command, or None if no command is assigned.
        """
        data = require_object(self.connection.get_json(self.__url_component("command/")), "asset command")
        if not data:
            return None
        command = require_object(data, "asset command", "command")["command"]
        return None if command == {} else SMMAssetCommand(self, command)

    def set_position(
        self, lat: float, lon: float, fix: int, alt: int | None, heading: int | None
    ) -> SMMAssetCommand | None:
        # pylint: disable=R0913,R0917
        """Update the geographical position and telemetry of this asset.

        Args:
            lat (float): Latitude in decimal degrees.
            lon (float): Longitude in decimal degrees.
            fix (int): GPS fix status (e.g., 0 for no fix, 1 for fix).
            alt (int, optional): Altitude in meters.
            heading (int, optional): Heading in degrees (0-359).

        Returns:
            SMMAssetCommand: The current asset command, if any, returned by the server.
        """
        path = f"/data/assets/{self.id}/position/add/"
        response = self.connection.post(
            path,
            data={"lat": lat, "lon": lon, "fix": fix, "alt": alt, "heading": heading},
        )
        if response.status_code == HTTPStatus.NO_CONTENT or response.text.strip() == "Continue":
            return None
        command = decode_json(response, path)
        return None if command == {} else SMMAssetCommand(self, command)

    def get_next_search(self, lat: float, lon: float) -> SMMSearch | None:
        """Return the next assigned, queued or nearby search, or None for an empty result."""
        path = "/search/find/closest/"
        response = self.connection.post(path, data={"asset_id": self.id, "latitude": lat, "longitude": lon})
        if response.status_code == HTTPStatus.NO_CONTENT:
            return None
        data = require_object(decode_json(response, path), "next search")
        if not data or data.get("object_url") == "/":
            return None
        url = data.get("object_url")
        if not isinstance(url, str):
            LOGGER.error("Invalid next search URL")
            raise SMMMalformedDataError("next search", TypeError("expected an object_url string"))
        try:
            parts = urlsplit(url).path.rstrip("/").split("/")
            if parts[-2] == "search":
                return SMMSearch(self.connection, positive_id(parts[-1]))
        except (IndexError, ValueError) as exc:
            LOGGER.error("Invalid next search URL")
            raise SMMMalformedDataError("next search", exc) from exc
        LOGGER.error("Invalid next search URL")
        raise SMMMalformedDataError("next search", ValueError("Invalid search URL"))

    def get_asset_data(self) -> dict[str, object]:
        """Return the asset record as a dictionary."""
        return require_object(self.connection.get_json(self.__url_component("")), "asset")

    def get_mission_data(self) -> dict[str, object]:
        """Return the asset's command, mission and search context as a dictionary."""
        return require_object(self.connection.get_json(self.__url_component("mission/")), "asset mission")

    def __str__(self) -> str:
        return f"{self.name} ({self.id})"


class SMMAssetType:
    # pylint: disable=R0903
    """An asset category used to match searches to available resources."""

    def __init__(self, connection: SMMConnection, type_id: int, name: str) -> None:
        self.connection = connection
        self.id = type_id
        self.name = name

    def __str__(self) -> str:
        return f"{self.name} ({self.id})"
