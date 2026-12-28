"""Search retrieval and lifecycle requests."""

import pytest
from responses.matchers import urlencoded_params_matcher

from smm_client.search import SMMSearch
from smm_client.types import SMMJSONDecodeError, SMMMalformedDataError, SMMPostHTTPError


@pytest.fixture
def search(connection):
    return SMMSearch(connection, 31)


def test_search_data(search, http):
    url = search.connection.base_url + "/search/31/"
    feature = {
        "id": 31,
        "properties": {"name": "Coast"},
        "geometry": {"type": "LineString", "coordinates": [[172, -43], [173, -44]]},
    }
    http.get(url, json={"features": [feature]})
    data = search.get_data()
    assert data.id == search.id
    assert data.properties["name"] == "Coast"
    assert [(p.lat, p.lng) for p in data.coords] == [(-43, 172), (-44, 173)]
    http.get(url, json={})
    assert search.get_data() is None
    http.get(url, json={"features": [{}]})
    with pytest.raises(SMMMalformedDataError):
        search.get_data()


def test_queue(search, http, asset):
    url = search.connection.base_url + "/search/31/queue/"
    http.post(url, body="Success")
    assert search.queue(None)
    assert http.calls[0].request.body is None
    http.post(url, status=403, match=[urlencoded_params_matcher({"asset": "7"})])
    with pytest.raises(SMMPostHTTPError):
        search.queue(asset)


def test_unavailable_search(search, http, asset):
    url = search.connection.base_url + "/search/31/"
    match = [urlencoded_params_matcher({"asset_id": "7"})]
    http.post(url + "begin/", body="Unavailable", match=match)
    assert search.begin(asset) is None
    http.post(url + "finished/", status=409, match=match)
    with pytest.raises(SMMPostHTTPError):
        search.finished(asset)


@pytest.mark.parametrize("payload", [{}, {"features": []}])
def test_empty_search(search, http, asset, payload):
    url = search.connection.base_url + "/search/31/"
    http.get(url, json=payload)
    http.post(url + "begin/", json=payload)
    assert search.get_data() is None
    assert search.begin(asset) is None


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"features": None},
        {"features": {}},
        {"features": [None]},
        {"features": [{"id": 31, "properties": {}, "geometry": {"coordinates": [[172, 91]]}}]},
    ],
)
def test_invalid_search(search, http, asset, payload):
    url = search.connection.base_url + "/search/31/"
    http.get(url, json=payload)
    http.post(url + "begin/", json=payload)
    with pytest.raises(SMMMalformedDataError):
        search.get_data()
    with pytest.raises(SMMMalformedDataError):
        search.begin(asset)


def test_invalid_begin_response(search, http, asset):
    http.post(search.connection.base_url + "/search/31/begin/", body="<html>invalid</html>")
    with pytest.raises(SMMJSONDecodeError):
        search.begin(asset)


@pytest.mark.parametrize("status", [200, 201, 202, 204, 299, 304])
def test_search_updates_use_http_status(search, http, asset, status):
    url = search.connection.base_url + "/search/31/"
    http.post(url + "queue/", status=status, body="Queued" if status == 200 else "")
    http.post(url + "finished/", status=status, body="Done" if status == 200 else "")
    expected = status != 304
    assert search.queue(asset) is expected
    assert search.finished(asset) is expected


def test_redirect_to_login_is_not_success(search, http, asset):
    url = search.connection.base_url
    http.post(url + "/search/31/queue/", status=302, headers={"Location": url + "/accounts/login/?next=search"})
    http.get(url + "/accounts/login/?next=search")
    assert not search.queue(asset)
