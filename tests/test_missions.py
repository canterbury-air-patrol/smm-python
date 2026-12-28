"""Mission membership, assignments and geometry."""

from unittest.mock import create_autospec

import pytest
from responses.matchers import json_params_matcher, urlencoded_params_matcher

from smm_client.assets import SMMAsset
from smm_client.connection import SMMConnection, SMMUser
from smm_client.geometry import SMMLine, SMMPoi, SMMPolygon
from smm_client.missions import SMMMission, SMMMissionAssetStatusValue
from smm_client.organizations import SMMOrganization
from smm_client.types import SMMDeleteHTTPError, SMMMalformedDataError, SMMMissingKeyError, SMMPoint, SMMPostHTTPError


@pytest.fixture
def mission():
    client = create_autospec(SMMConnection, instance=True)
    client.post.return_value.status_code = 200
    client.post.return_value.history = []
    return SMMMission(client, 4, "Coast")


@pytest.mark.parametrize("status", [200, 201, 202, 204])
def test_member_permissions(connection, http, status):
    mission = SMMMission(connection, 4, "Coast")
    url = connection.base_url + "/mission/4/users/"
    http.post(url, match=[urlencoded_params_matcher({"user": "8"})])
    member = mission.add_member(SMMUser(8, "sam"))
    for field in ("admin", "add_user", "add_organization"):
        http.patch(url + "8/", status=status, match=[json_params_matcher({field: field == "add_user"})])
    assert member.set_is_admin(value=False)
    assert member.set_can_add_users(value=True)
    assert member.set_can_add_organizations(value=False)


@pytest.mark.parametrize("status", [200, 201, 204])
def test_organization_permissions(mission, status):
    mission.connection.post.return_value.status_code = status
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
    row = {"id": 7, "name": "Rescue", "type_name": "Boat", "status": {"name": "Active"}}
    mission.connection.get_json.return_value = {"assets": [row]}
    assert mission.assets() == [row]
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


def test_close_follows_mission_details_redirect(connection, http):
    mission = SMMMission(connection, 4, "Coast")
    url = connection.base_url + "/mission/4/"
    http.post(url + "close/", status=302, headers={"Location": url + "details/"})
    http.get(url + "details/")
    mission.close()
    assert len(http.calls) == 2


def test_remove_asset_deletes_only_the_mission_assignment(connection, asset, http):
    mission = SMMMission(connection, 4, "Coast")
    http.delete(connection.base_url + "/mission/4/assets/7/", status=200)
    mission.remove_asset(asset)
    assert len(http.calls) == 1


@pytest.mark.parametrize("status", [304, 403, 500])
def test_mission_mutation_errors(connection, asset, http, status):
    mission = SMMMission(connection, 4, "Coast")
    url = connection.base_url + "/mission/4/"
    http.post(url + "close/", status=status)
    http.delete(url + "assets/7/", status=status)
    with pytest.raises(SMMPostHTTPError):
        mission.close()
    with pytest.raises(SMMDeleteHTTPError):
        mission.remove_asset(asset)


def test_login_redirect_is_not_a_successful_mission_update(connection, asset, http):
    mission = SMMMission(connection, 4, "Coast")
    url = connection.base_url + "/mission/4/"
    login = connection.base_url + "/accounts/login/"
    http.post(url + "close/", status=302, headers={"Location": login})
    http.delete(url + "assets/7/", status=302, headers={"Location": login})
    http.get(login)
    with pytest.raises(SMMPostHTTPError):
        mission.close()
    with pytest.raises(SMMDeleteHTTPError):
        mission.remove_asset(asset)


def test_session_mission_updates_send_csrf_token(http):
    url = "https://smm.example.org/map"
    http.get(url, headers={"Set-Cookie": "csrftoken=initial; Path=/"})
    http.post(url + "/accounts/login/", headers={"Set-Cookie": "sessionid=sample; Path=/"})
    connection = SMMConnection(url, "sam", "example")
    with connection:
        mission = SMMMission(connection, 4, "Coast")
        http.delete(url + "/mission/4/assets/7/", status=204)
        http.post(url + "/mission/4/close/", status=204)
        mission.remove_asset(SMMAsset(connection, 7, "Rescue"))
        mission.close()
        for call in http.calls[-2:]:
            assert call.request.headers["X-CSRFToken"] == "initial"


def test_external_reference_collection(mission):
    mission.connection.get_json.return_value = {"external_references": []}
    assert mission.get_external_references() == []
    mission.connection.get_json.return_value = {}
    with pytest.raises(SMMMissingKeyError) as error:
        mission.get_external_references()
    assert error.value.key == "external_references"


@pytest.mark.parametrize(
    "payload",
    [None, [], {"external_references": {}}, {"external_references": [None]}, {"external_references": [{"id": 4}]}],
)
def test_malformed_external_references(mission, payload):
    mission.connection.get_json.return_value = payload
    with pytest.raises(SMMMalformedDataError):
        mission.get_external_references()


def test_malformed_mission_collections(mission):
    mission.connection.get_json.return_value = {"organizations": [{"organization": None}]}
    with pytest.raises(SMMMalformedDataError):
        mission.get_organizations()
    mission.connection.get_json.return_value = {"assets": "invalid"}
    with pytest.raises(SMMMalformedDataError):
        mission.assets()


def test_partial_mission_context(asset, http):
    url = asset.connection.base_url + "/assets/7/mission/"
    http.get(url, json={"last_command": {}})
    assert SMMMission.get_mission_for_asset(asset) is None
    http.get(url, json={"mission_id": 4})
    with pytest.raises(SMMMalformedDataError):
        SMMMission.get_mission_for_asset(asset)
