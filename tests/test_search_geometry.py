"""GeoJSON handling shared by search retrieval and search start."""

from copy import deepcopy

import pytest

from smm_client.search import SMMSearch, SMMSearchData
from smm_client.types import SMMMalformedDataError

LINE = [[172, -43], [173, -44]]
OUTER = [[170, -45], [175, -45], [175, -40], [170, -40], [170, -45]]
HOLE = [[171, -44], [171, -43], [172, -44], [171, -44]]
ISLAND = [[176, -44], [177, -44], [177, -43], [176, -44]]


@pytest.mark.parametrize(
    ("kind", "coordinates", "positions"),
    [
        ("Point", [172, -43, 300], [[172, -43, 300]]),
        ("MultiPoint", LINE, LINE),
        ("LineString", LINE, LINE),
        ("MultiLineString", [LINE, LINE[::-1]], LINE + LINE[::-1]),
        ("Polygon", [OUTER, HOLE], OUTER + HOLE),
        ("MultiPolygon", [[OUTER, HOLE], [ISLAND]], OUTER + HOLE + ISLAND),
    ],
)
def test_geometry_positions(kind, coordinates, positions):
    geometry = {"type": kind, "coordinates": coordinates}
    original = deepcopy(geometry)
    data = SMMSearchData({"id": 31, "properties": {}, "geometry": geometry})
    assert data.geometry_type == kind
    assert [(p.lat, p.lng) for p in data.coords] == [(p[1], p[0]) for p in positions]
    assert data.raw_geometry == original
    assert geometry == original


def test_polygon_search_workflow(connection, asset, http):
    search = SMMSearch(connection, 31)
    url = connection.base_url + "/search/31/"
    geometry = {"type": "Polygon", "coordinates": [OUTER, HOLE]}
    payload = {"features": [{"id": 31, "properties": {"name": "Coast"}, "geometry": geometry}]}
    http.get(url, json=payload)
    http.post(url + "begin/", json=payload)
    for data in (search.get_data(), search.begin(asset)):
        assert data is not None
        assert data.geometry_type == "Polygon"
        assert data.raw_geometry["coordinates"][1] == HOLE
        assert len(data.coords) == len(OUTER) + len(HOLE)


@pytest.mark.parametrize(
    ("kind", "coordinates"),
    [
        ("Unknown", LINE),
        ("LinearRing", OUTER),
        ([], LINE),
        ("Point", []),
        ("Point", [172]),
        ("Point", [True, 0]),
        ("Point", [float("nan"), 0]),
        ("Point", [181, 0]),
        ("Point", [0, -91]),
        ("Point", LINE),
        ("LineString", [[172, -43]]),
        ("LineString", [172, -43]),
        ("MultiPoint", [None]),
        ("Polygon", LINE),
        ("Polygon", [OUTER[:-1]]),
        ("Polygon", [OUTER, LINE]),
        ("MultiLineString", [LINE, []]),
        ("MultiPolygon", [OUTER]),
    ],
)
def test_malformed_geometry(kind, coordinates):
    with pytest.raises(SMMMalformedDataError):
        SMMSearchData({"id": 31, "properties": {}, "geometry": {"type": kind, "coordinates": coordinates}})
