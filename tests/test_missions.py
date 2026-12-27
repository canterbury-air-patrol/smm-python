"""Mission membership, assignments and geometry."""

from unittest.mock import create_autospec

import pytest

from smm_client.connection import SMMConnection, SMMUser
from smm_client.geometry import SMMLine, SMMPoi, SMMPolygon
from smm_client.missions import SMMMission, SMMMissionAssetStatusValue
from smm_client.organizations import SMMOrganization
from smm_client.types import SMMMissingKeyError, SMMPoint


@pytest.fixture
def mission():
    client = create_autospec(SMMConnection, instance=True)
    client.post.return_value.status_code = 200
    return SMMMission(client, 4, "Coast")


def test_member_permissions(mission):
    post = mission.connection.post
    member = mission.add_member(SMMUser(8, "sam"))
    post.assert_called_once_with("/mission/4/users/add/", {"user": "sam"})
    assert member.set_is_admin(value=False)
    post.assert_called_with("/mission/4/users/8/", {"admin": False})
    assert member.set_can_add_users(value=True)
    post.assert_called_with("/mission/4/users/8/", {"add_user": True})
    assert member.set_can_add_organizations(value=False)
    post.assert_called_with("/mission/4/users/8/", {"add_organization": False})


def test_organization_permissions(mission):
    post = mission.connection.post
    group = mission.add_organization(SMMOrganization(mission.connection, 3, "Team"))
    post.assert_called_once_with("/mission/4/organizations/", {"organization": 3})
    assert group.set_can_add_users(value=True)
    post.assert_called_with("/mission/4/organizations/3/", {"add_user": True})
    assert group.set_can_add_organizations(value=False)
    post.assert_called_with("/mission/4/organizations/3/", {"add_organization": False})
    mission.connection.get_json.return_value = {"organizations": [{"organization": {"id": 3, "name": "Team"}}]}
    assert mission.get_organizations()[0].organization.name == "Team"


def test_asset_assignment(mission, asset):
    post = mission.connection.post
    mission.add_asset(asset)
    post.assert_called_once_with("/mission/4/assets/", {"asset": 7})
    mission.set_asset_command(asset, "Return", "Weather", SMMPoint(-43, 172))
    post.assert_called_with(
        "/mission/4/assets/command/set/",
        {"asset": 7, "command": "Return", "reason": "Weather", "latitude": -43, "longitude": 172},
    )
    mission.set_asset_status(asset, SMMMissionAssetStatusValue(2, "Active", "Working"), "En route")
    post.assert_called_with("/mission/4/assets/7/status/", {"value_id": 2, "notes": "En route"})
    mission.connection.get_json.return_value = {"assets": ["Rescue"]}
    assert mission.assets() == ["Rescue"]
    mission.connection.get_json.assert_called_with("/mission/4/assets/?include_removed=False")
    mission.connection.get_json.return_value = {}
    with pytest.raises(SMMMissingKeyError):
        mission.assets("removed")
    mission.connection.get_json.assert_called_with("/mission/4/assets/?include_removed=True")


def test_external_reference(mission):
    path = "/mission/4/externalreferences/"
    fields = {"name": "Incident", "code": "SAR", "url": None, "notes": "Training"}
    mission.add_external_reference(**fields)
    mission.connection.post.assert_called_once_with(path, fields)
    mission.connection.get_json.return_value = {"external_references": [{"id": 9, **fields}]}
    (ref,) = mission.get_external_references()
    assert ref.code == "SAR"
    updated = {**fields, "notes": "Closed"}
    ref.update(**updated)
    mission.connection.post.assert_called_with(path + "9/", updated)
    ref.delete()
    mission.connection.delete.assert_called_once_with(path + "9/")


def test_create_geometry(mission):
    post = mission.connection.post
    post.return_value.json.return_value = {"features": [{"properties": {"pk": 12}}]}
    points = [SMMPoint(-43, 172), SMMPoint(-44, 173), SMMPoint(-44, 172)]
    poi = mission.add_waypoint(points[0], "Start")
    post.assert_called_with("/mission/4/data/pois/create/", {"lat": -43, "lon": 172, "label": "Start"})
    assert isinstance(poi, SMMPoi)
    assert poi.geo_id == 12
    fields = {
        "points": 3,
        "label": "Coast",
        "point0_lat": -43,
        "point0_lng": 172,
        "point1_lat": -44,
        "point1_lng": 173,
        "point2_lat": -44,
        "point2_lng": 172,
    }
    line = mission.add_line(points, "Coast")
    post.assert_called_with("/mission/4/data/userlines/create/", fields)
    assert isinstance(line, SMMLine)
    polygon = mission.add_polygon(points, "Coast")
    post.assert_called_with("/mission/4/data/userpolygons/create/", fields)
    assert isinstance(polygon, SMMPolygon)
    assert polygon.geo_id == line.geo_id == 12
