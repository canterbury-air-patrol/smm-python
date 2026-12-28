"""Public resource creation endpoints and their JSON response contracts."""

import pytest
from responses.matchers import urlencoded_params_matcher

from smm_client.types import SMMParseError


@pytest.mark.parametrize("status", [200, 201])
def test_public_creation_workflow(connection, http, status):
    def expect(path, form, reply):
        http.post(connection.base_url + path, json=reply, status=status, match=[urlencoded_params_matcher(form)])

    expect("/api/users/", {"username": "pilot", "password": "example"}, {"id": 5, "username": "pilot"})
    expect("/assets/types/", {"name": "Boat", "description": "Marine"}, {"id": 2, "name": "Boat"})
    expect("/assets/", {"owner": "5", "name": "Rescue", "asset_type": "2"}, {"id": 7, "name": "Rescue"})
    expect(
        "/assets/status/values/",
        {"name": "Down", "description": "Repair", "inop": "True"},
        {"id": 9, "name": "Down", "description": "Repair", "inop": True},
    )
    expect(
        "/mission/asset/status/values/",
        {"name": "Active", "description": "Tasked"},
        {"id": 10, "name": "Active", "description": "Tasked"},
    )
    user = connection.create_user("pilot", "example")
    kind = connection.create_asset_type("Boat", "Marine")
    asset = connection.create_asset(user, "Rescue", kind)
    assert (user.username, kind.name, asset.id, asset.name) == ("pilot", "Boat", 7, "Rescue")
    assert asset.connection is connection
    value = connection.create_asset_status_value("Down", "Repair", inop=True)
    assert (value.id, value.name, value.description, value.inop) == (9, "Down", "Repair", True)
    assignment = connection.create_mission_asset_status_value("Active", "Tasked")
    assert (assignment.id, assignment.name, assignment.description) == (10, "Active", "Tasked")


@pytest.mark.parametrize("payload", [{"id": 0, "name": "Boat"}, {"id": 5}, [], {}])
def test_invalid_creation_response(connection, http, payload):
    http.post(connection.base_url + "/assets/types/", json=payload, status=201)
    with pytest.raises(SMMParseError):
        connection.create_asset_type("Boat", "Marine")
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 201, "headers": {"Location": "/mission/42/details/"}},
        {"status": 201, "headers": {"Location": "/mission/42/"}},
        {"status": 202, "json": {"id": "42"}},
    ],
)
def test_created_mission(connection, http, reply):
    http.post(connection.base_url + "/mission/new/", **reply)
    mission = connection.create_mission("Coast", "Training")
    assert (mission.id, mission.name) == (42, "Coast")


def test_no_mission_body(connection, http):
    http.post(connection.base_url + "/mission/new/", status=204)
    assert connection.create_mission("Coast", "Training") is None


def test_malformed_mission_result(connection, http):
    http.post(connection.base_url + "/mission/new/", status=201, json={"id": None})
    with pytest.raises(SMMParseError):
        connection.create_mission("Coast", "Training")
