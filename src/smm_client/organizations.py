# SPDX-FileCopyrightText: 2024-present Canterbury Air Patrol Inc <github@canterburyairpatrol.org>
#
# SPDX-License-Identifier: MIT
"""
Search Management Map - Organizations
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from smm_client._logging import LOGGER
from smm_client._responses import list_field
from smm_client.assets import SMMAsset
from smm_client.types import SMMMalformedDataError

if TYPE_CHECKING:
    from smm_client.connection import SMMConnection, SMMUser


class SMMOrganizationUser:
    # pylint: disable=R0903
    """A user membership with role and assignment history."""

    def __init__(
        self,
        organization: SMMOrganization,
        username: str,
        role: str,
        added: str,
        added_by: str,
        removed: str | None,
        removed_by: str | None,
    ) -> None:
        # pylint: disable=R0913, R0917
        self.organization = organization
        self.username = username
        self.role = role
        self.added = added
        self.added_by = added_by
        self.removed = removed
        self.removed_by = removed_by

    def __str__(self) -> str:
        return f"{self.username} ({self.role}) in {self.organization}"


class SMMOrganizationAsset:
    # pylint: disable=R0903
    """An asset assignment with its organization and assignment history."""

    def __init__(
        self,
        organization: SMMOrganization,
        asset: SMMAsset,
        added: str,
        added_by: str,
        removed: str | None,
        removed_by: str | None,
    ) -> None:
        # pylint: disable=R0913, R0917
        self.organization = organization
        self.asset = asset
        self.added = added
        self.added_by = added_by
        self.removed = removed
        self.removed_by = removed_by

    def __str__(self) -> str:
        return f"{self.asset} in {self.organization}"


class SMMOrganization:
    """An organization with member and asset assignments."""

    def __init__(self, connection: SMMConnection, org_id: int, name: str) -> None:
        self.connection = connection
        self.id = org_id
        self.name = name

    def __str__(self) -> str:
        return self.name

    def __url_component(self, page: str) -> str:
        return f"/organization/{self.id}/{page}"

    def get_members(self) -> list[SMMOrganizationUser]:
        """Return user memberships with roles and assignment history."""
        path = self.__url_component("")
        rows = list_field(self.connection.get_json(path), path, "members")
        try:
            return [
                SMMOrganizationUser(
                    self,
                    member_json["user"],
                    member_json["role"],
                    member_json["added"],
                    member_json["added_by"],
                    member_json["removed"],
                    member_json["removed_by"],
                )
                for member_json in rows
            ]
        except (KeyError, TypeError) as exc:
            LOGGER.error("Invalid organization member response")
            raise SMMMalformedDataError("organization member", exc) from exc

    def add_member(self, user: SMMUser, role: str = "M") -> None:
        """Add a user with the given role, defaulting to ordinary membership."""
        self.connection.post(self.__url_component(f"user/{user.username}/"), data={"role": role})

    def remove_member(self, user: SMMUser) -> None:
        """Remove a member from this organization."""
        self.connection.delete(self.__url_component(f"user/{user.username}/"))

    def get_assets(self) -> list[SMMOrganizationAsset]:
        """Return asset assignments and their assignment history."""
        path = self.__url_component("assets/")
        rows = list_field(self.connection.get_json(path), path, "assets")
        try:
            return [
                SMMOrganizationAsset(
                    self,
                    SMMAsset(self.connection, asset_json["asset"]["id"], asset_json["asset"]["name"]),
                    asset_json["added"],
                    asset_json["added_by"],
                    asset_json["removed"],
                    asset_json["removed_by"],
                )
                for asset_json in rows
            ]
        except (KeyError, TypeError) as exc:
            LOGGER.error("Invalid organization asset response")
            raise SMMMalformedDataError("organization asset", exc) from exc

    def add_asset(self, asset: SMMAsset) -> None:
        """Add an asset to this organization."""
        self.connection.post(self.__url_component(f"assets/{asset.id}/"))

    def remove_asset(self, asset: SMMAsset) -> None:
        """Remove an asset from this organization."""
        self.connection.delete(self.__url_component(f"assets/{asset.id}/"))
