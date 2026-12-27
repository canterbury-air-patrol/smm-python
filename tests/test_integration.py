"""Run the client against an ordered sequence of mock SMM endpoints."""

import responses
from responses.matchers import urlencoded_params_matcher
from responses.registries import OrderedRegistry

from smm_client import SMMConnection


def test_asset_search_workflow():
    base = "https://smm.example.org/map"
    search_url = base + "/search/31/"
    feature = {
        "id": 31,
        "properties": {"name": "Coast"},
        "geometry": {"type": "LineString", "coordinates": [[172, -43], [173, -44]]},
    }
    with responses.RequestsMock(registry=OrderedRegistry) as server:
        server.get(base + "/assets/", json={"assets": [{"id": 7, "name": "Rescue"}]})
        server.post(
            base + "/search/find/closest/",
            match=[urlencoded_params_matcher({"asset_id": "7", "latitude": "-43", "longitude": "172"})],
            json={"object_url": search_url},
        )
        server.post(search_url + "queue/", match=[urlencoded_params_matcher({"asset": "7"})], body="Success")
        assigned = [urlencoded_params_matcher({"asset_id": "7"})]
        server.post(search_url + "begin/", match=assigned, json={"features": [feature]})
        server.post(search_url + "finished/", match=assigned, body="Completed")

        client = SMMConnection(base + "/", token="example")
        with client.session:
            (asset,) = client.get_assets()
            search = asset.get_next_search(-43, 172)
            assert search is not None
            assert search.queue(asset)
            data = search.begin(asset)
            assert data is not None
            assert data.id == 31
            assert [(point.lat, point.lng) for point in data.coords] == [(-43, 172), (-44, 173)]
            assert search.finished(asset)
        for call in server.calls:
            assert call.request.headers["Authorization"] == "Bearer example"
