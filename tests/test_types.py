"""Coordinate limits apply equally to construction and updates."""

import pytest

from smm_client.types import LatitudeError, LongitudeError, SMMPoint


@pytest.mark.parametrize(("lat", "lng"), [(-90, -180), (90, 180), (0, 0), (-43.5, 172.6)])
def test_coordinate_aliases(lat, lng):
    point = SMMPoint(lat, lng)
    assert (point.latitude, point.longitude) == (lat, lng)
    point.latitude, point.longitude = -lat, -lng
    assert (point.lat, point.lng) == (-lat, -lng)


@pytest.mark.parametrize("sign", [-1, 1])
def test_invalid_latitude(sign):
    invalid = sign * 90.001
    with pytest.raises(LatitudeError):
        SMMPoint(invalid, 0)
    point = SMMPoint(5, 10)
    with pytest.raises(LatitudeError):
        point.lat = invalid
    assert point.latitude == 5


@pytest.mark.parametrize("sign", [-1, 1])
def test_invalid_longitude(sign):
    invalid = sign * 180.001
    with pytest.raises(LongitudeError):
        SMMPoint(0, invalid)
    point = SMMPoint(5, 10)
    with pytest.raises(LongitudeError):
        point.longitude = invalid
    assert point.lng == 10
