"""Asset status, telemetry and assignments."""

import pytest
from responses.matchers import urlencoded_params_matcher

from smm_client.missions import SMMMission
from smm_client.types import SMMJSONDecodeError, SMMMalformedDataError

COMMAND = {
    "id": 2,
    "issued": "12:00",
    "issued_by": "Sam",
    "action_txt": "Return",
    "latitude": -43,
    "longitude": 172,
    "reason": "Weather",
    "response": {"by": "Alex", "type": "ACK", "message": "Returning"},
}


def test_asset_status(asset, http):
    url = asset.connection.base_url + "/assets/7/status/"
    http.get(url, json={})
    assert asset.get_status() is None
    http.post(url, match=[urlencoded_params_matcher({"value_id": "3", "notes": "Ready"})])
    asset.set_status("3", "Ready")
    http.get(url, json={"status": "Available", "inop": False, "since": "10:00", "notes": "Ready"})
    status = asset.get_status()
    assert status.asset is asset
    assert (status.status, status.notes) == ("Available", "Ready")
    http.get(url, json={"status": "Available"})
    with pytest.raises(SMMMalformedDataError):
        asset.get_status()


def test_command(asset, http):
    url = asset.connection.base_url + "/assets/7/command/"
    http.get(url, json={})
    http.get(url, json={"command": COMMAND})
    http.get(url, json={"command": {"issued": "12:00"}})
    assert asset.get_command() is None
    command = asset.get_command()
    assert (command.command, command.response_message) == ("Return", "Returning")
    assert (command.position.lat, command.position.lng) == (-43, 172)
    with pytest.raises(SMMMalformedDataError):
        asset.get_command()


def test_position(asset, http):
    url = asset.connection.base_url + "/data/assets/7/position/add/"
    fields = {"lat": "-43", "lon": "172", "fix": "1"}
    http.post(url, match=[urlencoded_params_matcher(fields)], status=204)
    assert asset.set_position(-43, 172, 1, None, None) is None
    http.post(url, match=[urlencoded_params_matcher({**fields, "alt": "120", "heading": "0"})], json=COMMAND)
    assert asset.set_position(-43, 172, 1, 120, 0).command == "Return"


@pytest.mark.parametrize("payload", [{}, {"object_url": "/"}])
def test_no_next_search(asset, http, payload):
    http.post(asset.connection.base_url + "/search/find/closest/", json=payload)
    assert asset.get_next_search(-43, 172) is None


def test_asset_context(asset, http):
    url = asset.connection.base_url + "/assets/7/"
    http.get(url, json={"name": "Rescue"})
    http.get(url + "mission/", json={})
    http.get(url + "mission/", json={"mission_id": 4, "mission_name": "Coast"})
    assert asset.get_asset_data()["name"] == asset.name
    assert SMMMission.get_mission_for_asset(asset) is None
    mission = SMMMission.get_mission_for_asset(asset)
    assert mission is not None
    assert (mission.id, mission.name) == (4, "Coast")


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"command": []},
        {"command": {"id": 1}},
        {"command": {**COMMAND, "response": None}},
        {"command": {**COMMAND, "latitude": 91}},
    ],
)
def test_invalid_command(asset, http, payload):
    http.get(asset.connection.base_url + "/assets/7/command/", json=payload)
    with pytest.raises(SMMMalformedDataError):
        asset.get_command()


def test_empty_asset_responses(asset, http):
    url = asset.connection.base_url
    http.get(url + "/assets/7/command/", json={"command": {}})
    assert asset.get_command() is None
    http.get(url + "/assets/7/status/", json=[])
    with pytest.raises(SMMMalformedDataError):
        asset.get_status()
    position = url + "/data/assets/7/position/add/"
    http.post(position, body="Continue")
    http.post(position, json={})
    http.post(position, body="invalid")
    for _ in range(2):
        assert asset.set_position(-43, 172, 1, None, None) is None
    with pytest.raises(SMMJSONDecodeError):
        asset.set_position(-43, 172, 1, None, None)


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"object_url": None},
        {"object_url": "/search/bad/"},
        {"object_url": "bad"},
        {"object_url": "/assets/4/"},
        {"error": "bad"},
    ],
)
def test_malformed_next_search(asset, http, payload):
    http.post(asset.connection.base_url + "/search/find/closest/", json=payload)
    with pytest.raises(SMMMalformedDataError):
        asset.get_next_search(-43, 172)


def test_next_search_response(asset, http):
    url = asset.connection.base_url + "/search/find/closest/"
    http.post(url, status=204)
    http.post(url, body="invalid")
    http.post(url, json={"object_url": "/search/31/?source=queue"})
    assert asset.get_next_search(-43, 172) is None
    with pytest.raises(SMMJSONDecodeError):
        asset.get_next_search(-43, 172)
    assert asset.get_next_search(-43, 172).id == 31
