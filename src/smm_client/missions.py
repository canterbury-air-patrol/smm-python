# SPDX-FileCopyrightText: 2024-present Canterbury Air Patrol Inc <github@canterburyairpatrol.org>
#
# SPDX-License-Identifier: MIT
"""
Search Management Map - Missions
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import requests

from smm_client._logging import LOGGER
from smm_client._responses import records, require_object, succeeded
from smm_client.geometry import SMMLine, SMMPoi, SMMPolygon, _parse_features_pk
from smm_client.organizations import SMMOrganization
from smm_client.types import SMMDeleteHTTPError, SMMPostHTTPError

if TYPE_CHECKING:
    from smm_client.assets import SMMAsset
    from smm_client.connection import SMMConnection, SMMUser
    from smm_client.types import SMMPoint


class SMMMissionAssetStatusValue:
    # pylint: disable=R0903
    """A selectable status for an asset assigned to a mission."""

    def __init__(self, value_id: int, name: str, description: str) -> None:
        self.id = value_id
        self.name = name
        self.description = description


class SMMMissionOrganization:
    """An organization membership and its permissions within one mission."""

    def __init__(self, mission: SMMMission, organization: SMMOrganization) -> None:
        self.mission = mission
        self.organization = organization

    def set_can_add_organizations(self, *, value: bool) -> bool:
        """Set whether the organization can invite organizations and return whether the update succeeded."""
        response = self.mission.post(f"organizations/{self.organization.id}/", {"add_organization": value})
        return succeeded(response)

    def set_can_add_users(self, *, value: bool) -> bool:
        """Set whether the organization can add users and return whether the update succeeded."""
        response = self.mission.post(f"organizations/{self.organization.id}/", {"add_user": value})
        return succeeded(response)


class SMMMissionMember:
    """A user membership and its permissions within one mission."""

    def __init__(self, mission: SMMMission, user: SMMUser) -> None:
        self.mission = mission
        self.user = user

    def _set_permission(self, field: str, *, value: bool) -> bool:
        path = f"/mission/{self.mission.id}/users/{self.user.id}/"
        return succeeded(self.mission.connection.patch(path, {field: value}))

    def set_is_admin(self, *, value: bool) -> bool:
        """Grant or revoke mission administrator rights and return whether the update succeeded."""
        return self._set_permission("admin", value=value)

    def set_can_add_organizations(self, *, value: bool) -> bool:
        """Set whether this member can add organizations and return whether the update succeeded."""
        return self._set_permission("add_organization", value=value)

    def set_can_add_users(self, *, value: bool) -> bool:
        """Set whether this member can add users and return whether the update succeeded."""
        return self._set_permission("add_user", value=value)


class SMMMissionExternalReference:
    """An editable link between a mission and an external record."""

    def __init__(self, mission: SMMMission, data: dict) -> None:
        self.mission = mission
        self.id = data["id"]
        self.name = data["name"]
        self.code = data["code"]
        self.url = data["url"]
        self.notes = data["notes"]

    def delete(self) -> None:
        """Remove the reference from the mission."""
        self.mission.delete(f"externalreferences/{self.id}/")

    def update(self, name: str, code: str | None, url: str | None, notes: str | None) -> None:
        """Replace the reference details on the server without refreshing this object."""
        self.mission.post(
            f"externalreferences/{self.id}/",
            {
                "name": name,
                "code": code,
                "url": url,
                "notes": notes,
            },
        )


class SMMMission:
    """A mission and its members, assets, reference records and search geometry."""

    def __init__(self, connection: SMMConnection, mission_id: int, name: str) -> None:
        """
        Initializes a mission object.

        Args:
            connection (SMMConnection): The connection to the SMM server.
            mission_id (int): The unique ID of the mission.
            name (str): The name of the mission.
        """
        self.connection = connection
        self.id = mission_id
        self.name = name

    def __str__(self) -> str:
        return f"{self.name} ({self.id})"

    def __url_component(self, page: str) -> str:
        return f"/mission/{self.id}/{page}"

    def post(self, page: str, data: object) -> requests.Response:
        """Perform a POST request to a mission-specific endpoint.

        Args:
            page (str): The endpoint path relative to the mission URL.
            data (object): The data to send in the POST request.
        """
        return self.connection.post(self.__url_component(page), data)

    def get_json(self, page: str) -> object:
        """Fetch and decode JSON from a mission-specific endpoint.

        Args:
            page (str): The endpoint path relative to the mission URL.

        Returns:
            object: The decoded JSON value.
        """
        return self.connection.get_json(self.__url_component(page))

    def delete(self, page: str) -> None:
        """Perform a DELETE request to a mission-specific endpoint.

        Args:
            page (str): The endpoint path relative to the mission URL.
        """
        self.connection.delete(self.__url_component(page))

    def add_member(self, user: SMMUser) -> SMMMissionMember:
        """Add a user as a member of this mission.

        Args:
            user (SMMUser): The user to add.

        Returns:
            SMMMissionMember: The membership object.
        """
        self.post("users/", data={"user": user.id})
        return SMMMissionMember(self, user)

    def add_organization(self, organization: SMMOrganization) -> SMMMissionOrganization:
        """Add an organization to this mission.

        Args:
            organization (SMMOrganization): The organization to add.

        Returns:
            SMMMissionOrganization: The organization membership object.
        """
        self.post("organizations/", data={"organization": organization.id})
        return SMMMissionOrganization(self, organization)

    def get_organizations(self) -> list[SMMMissionOrganization]:
        """Return organization memberships for this mission."""
        data = self.get_json("organizations/")
        result = []
        for row in records(data, "organizations/", "organizations", "organization"):
            org = require_object(row["organization"], "mission organization", "id", "name")
            result.append(SMMMissionOrganization(self, SMMOrganization(self.connection, org["id"], org["name"])))
        return result

    def add_asset(self, asset: SMMAsset) -> None:
        """Assign an existing asset to this mission."""
        self.post("assets/", data={"asset": asset.id})

    def remove_asset(self, asset: SMMAsset) -> None:
        """End the assignment without deleting the asset."""
        path = self.__url_component(f"assets/{asset.id}/")
        response = self.connection.delete(path)
        if response.history or not requests.codes["ok"] <= response.status_code < requests.codes["multiple_choices"]:
            LOGGER.error("Unexpected asset removal response")
            raise SMMDeleteHTTPError(path, requests.HTTPError("Expected a direct 2xx response", response=response))

    def set_asset_command(self, asset: SMMAsset, command: str, reason: str, point: SMMPoint | None = None) -> None:
        """Set the command for a specific asset."""
        data = {
            "asset": asset.id,
            "command": command,
            "reason": reason,
        }
        if point is not None:
            data["latitude"] = point.latitude
            data["longitude"] = point.longitude
        self.post("assets/command/set/", data)

    def set_asset_status(self, asset: SMMAsset, status: SMMMissionAssetStatusValue, notes: str) -> None:
        """Set the status of a specific asset in the mission."""
        data = {
            "value_id": status.id,
            "notes": notes,
        }
        self.post(f"assets/{asset.id}/status/", data)

    def close(self) -> None:
        """Close the mission and release its assigned assets."""
        path = self.__url_component("close/")
        response = self.connection.post(path)
        if not requests.codes["ok"] <= response.status_code < requests.codes["multiple_choices"]:
            LOGGER.error("Unexpected mission closure response")
            raise SMMPostHTTPError(
                path, requests.HTTPError(f"Unexpected status {response.status_code}", response=response)
            )
        # The server redirects to mission details on success, or to login for an expired session.
        if response.history and not urlsplit(response.url).path.endswith(self.__url_component("details/")):
            LOGGER.error("Unexpected mission closure response")
            raise SMMPostHTTPError(path, requests.HTTPError("Unexpected redirect", response=response))

    def assets(self, include: str = "active") -> list[dict[str, object]]:
        """Return asset dictionaries with IDs, names, type details and optional status.

        Pass include="removed" to include past assignments alongside active ones.
        """
        include_removed = str(include == "removed")
        data = self.connection.get_json(self.__url_component(f"assets/?include_removed={include_removed}"))
        return records(data, "assets/", "assets", "id", "name")

    def add_waypoint(self, point: SMMPoint, label: str) -> SMMPoi | None:
        """Create a waypoint and return it, or None for a no-content response."""
        results = self.post("data/pois/create/", {"lat": point.lat, "lon": point.lng, "label": label})
        pk = _parse_features_pk(results, "mission waypoint")
        return SMMPoi(self, pk) if pk is not None else None

    def _populate_points(self, points: list[SMMPoint], label) -> object:
        """
        Add the points to data
        """
        data = {
            "points": len(points),
            "label": label,
        }
        i = 0
        for point in points:
            data[f"point{i}_lat"] = point.lat
            data[f"point{i}_lng"] = point.lng
            i = i + 1
        return data

    def add_line(self, points: list[SMMPoint], label: str) -> SMMLine | None:
        """Create a line in point order and return it, or None for a no-content response."""
        data = self._populate_points(points, label)
        results = self.post("data/userlines/create/", data)
        pk = _parse_features_pk(results, "mission line")
        return SMMLine(self, pk) if pk is not None else None

    def add_polygon(self, points: list[SMMPoint], label: str) -> SMMPolygon | None:
        """Create a polygon and return it, or None for a no-content response."""
        data = self._populate_points(points, label)
        results = self.post("data/userpolygons/create/", data)
        pk = _parse_features_pk(results, "mission polygon")
        return SMMPolygon(self, pk) if pk is not None else None

    @classmethod
    def get_mission_for_asset(cls, asset: SMMAsset) -> SMMMission | None:
        """Return the asset's current mission or None when it is unassigned."""
        data = require_object(asset.get_mission_data(), "asset mission")
        if "mission_id" not in data and "mission_name" not in data:
            return None
        require_object(data, "asset mission", "mission_id", "mission_name")
        return cls(asset.connection, data["mission_id"], data["mission_name"])

    def get_external_references(self) -> list[SMMMissionExternalReference]:
        """Return the current external references for this mission."""
        path = "externalreferences/"
        rows = records(self.get_json(path), path, "external_references", "id", "name", "code", "url", "notes")
        return [SMMMissionExternalReference(self, row) for row in rows]

    def add_external_reference(self, name: str, code: str | None, url: str | None, notes: str | None) -> None:
        """Link the mission to an external record with optional code, URL and notes."""
        self.post(
            "externalreferences/",
            {
                "name": name,
                "code": code,
                "url": url,
                "notes": notes,
            },
        )
