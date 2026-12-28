"""Search creation from mission geometry."""

import pytest
from responses.matchers import urlencoded_params_matcher

from smm_client.assets import SMMAssetType
from smm_client.geometry import SMMLine, SMMPoi, SMMPolygon
from smm_client.missions import SMMMission
from smm_client.types import SMMParseError, SMMPoint


@pytest.mark.parametrize(
    ("shape", "method", "path", "options"),
    [
        (SMMPoi, "create_sector_search", "sector/create/", {}),
        (SMMPoi, "create_expanding_box_search", "expandingbox/create/", {"iterations": 3, "first_bearing": 45}),
        (SMMLine, "create_shoreline_search", "shoreline/create/", {}),
        (SMMLine, "create_trackline_search", "trackline/create/", {}),
        (SMMLine, "create_creepingline_search", "creepingline/create/track/", {"width": 500}),
        (SMMPolygon, "create_creepingline_search", "creepingline/create/polygon/", {}),
    ],
)
def test_create_search(connection, http, shape, method, path, options):
    geometry = shape(SMMMission(connection, 4, "Coast"), 12)
    fields = {"poi_id": "12", "asset_type_id": "2", "sweep_width": "100"}
    fields.update({key: str(value) for key, value in options.items()})
    http.post(
        connection.base_url + "/search/" + path,
        match=[urlencoded_params_matcher(fields)],
        json={"features": [{"properties": {"pk": 31}}]},
    )
    create = getattr(geometry, method)
    assert create(100, SMMAssetType(connection, 2, "Boat"), **options) == 31


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"features": []},
        {"features": None},
        {"features": [{"properties": {}}]},
        {"features": [{"properties": {"pk": None}}]},
    ],
)
def test_missing_search_id(connection, http, payload):
    poi = SMMPoi(SMMMission(connection, 4, "Coast"), 12)
    http.post(connection.base_url + "/search/sector/create/", json=payload)
    with pytest.raises(SMMParseError) as error:
        poi.create_sector_search(100, SMMAssetType(connection, 2, "Boat"))
    assert error.value.resource == "sector search"


def test_string_feature_id(connection, http):
    poi = SMMPoi(SMMMission(connection, 4, "Coast"), 12)
    http.post(connection.base_url + "/search/sector/create/", json={"features": [{"properties": {"pk": "31"}}]})
    assert poi.create_sector_search(100, SMMAssetType(connection, 2, "Boat")) == 31


@pytest.mark.parametrize("status", [201, 202, 204])
def test_geometry_and_search_creation(connection, http, status):
    mission = SMMMission(connection, 4, "Coast")
    body = {} if status == 204 else {"json": {"features": [{"properties": {"pk": 31}}]}}
    http.post(connection.base_url + "/mission/4/data/pois/create/", status=status, **body)
    http.post(connection.base_url + "/search/sector/create/", status=status, **body)
    waypoint = mission.add_waypoint(SMMPoint(-43, 172), "Start")
    search_id = SMMPoi(mission, 12).create_sector_search(100, SMMAssetType(connection, 2, "Boat"))
    if status == 204:
        assert waypoint is None
        assert search_id is None
    else:
        assert waypoint is not None
        assert waypoint.geo_id == search_id == 31
