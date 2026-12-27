"""Exercise connection resource helpers through the HTTP adapter."""

import pytest
from responses.matchers import urlencoded_params_matcher

from smm_client import SMMConnection
from smm_client.types import (
    SMMCSRFTokenError,
    SMMDeleteHTTPError,
    SMMError,
    SMMJSONDecodeError,
    SMMLoginNoSessionError,
    SMMMalformedDataError,
    SMMMissingKeyError,
    SMMParseError,
    SMMUnexpectedRedirectError,
)


@pytest.mark.parametrize(
    ("method", "path", "key"),
    [
        ("get_assets", "/assets/", "assets"),
        ("get_missions", "/mission/list/?only=all", "missions"),
        ("get_asset_types", "/assets/assettypes/", "asset_types"),
        ("get_asset_status_values", "/assets/status/values/", "values"),
        ("get_mission_asset_status_values", "/mission/asset/status/values/", "values"),
        ("get_organizations", "/organization/?only=mine", "organizations"),
    ],
)
def test_list_resources(connection, http, method, path, key):
    url = connection.base_url + path
    item = {"id": 8, "name": "Test", "description": "Example", "inop": False}
    http.get(url, json={key: [item]})
    http.get(url, json={})
    fetch = getattr(connection, method)
    (resource,) = fetch()
    assert (resource.id, resource.name) == (8, "Test")
    with pytest.raises(SMMMissingKeyError) as error:
        fetch()
    assert isinstance(error.value, SMMError)
    payload: object
    for payload in ([], {key: {}}, {key: [None]}, {key: [{"id": 1}]}):
        http.get(url, json=payload)
        with pytest.raises(SMMMalformedDataError):
            fetch()


def test_create_mission_redirect(connection, http):
    target = connection.base_url + "/mission/27/view/"
    http.post(
        connection.base_url + "/mission/new/",
        status=302,
        headers={"Location": target},
        match=[urlencoded_params_matcher({"mission_name": "Coast", "mission_description": "Training"})],
    )
    http.get(target)
    mission = connection.create_mission("Coast", "Training")
    assert (mission.id, mission.name) == (27, "Coast")


def test_get_or_create_organization(connection, http):
    url = connection.base_url + "/organization/"
    team = {"id": 42, "name": "Team"}
    http.get(url + "?only=mine", json={"organizations": []})
    http.post(url, json=team)
    http.get(url + "?only=mine", json={"organizations": [team]})
    assert connection.get_or_create_organization("Team").id == 42
    assert connection.get_or_create_organization("Team").id == 42
    assert len(http.calls) == 3


def test_request_errors(connection, http):
    url = connection.base_url + "/organization/"
    http.get(url, body="invalid")
    http.post(url, json={})
    http.delete(url, status=403)
    with pytest.raises(SMMJSONDecodeError):
        connection.get_organizations(all_orgs=True)
    with pytest.raises(SMMParseError):
        connection.create_organization("Team")
    with pytest.raises(SMMDeleteHTTPError):
        connection.delete("/organization/")


def test_missing_login_cookies(http):
    url = "https://smm.example.org/map"
    http.get(url)
    with pytest.raises(SMMCSRFTokenError):
        SMMConnection(url, "user", "example")
    http.get(url, headers={"Set-Cookie": "csrftoken=test; Path=/"})
    http.post(url + "/accounts/login/")
    with pytest.raises(SMMLoginNoSessionError):
        SMMConnection(url, "user", "example")


@pytest.mark.parametrize(
    "destination", ["/", "/mission/bad/details/", "/mission/-1/view/", "/login/?next=/mission/7/view/"]
)
def test_invalid_mission_redirect(connection, http, destination):
    target = connection.base_url + destination
    http.post(connection.base_url + "/mission/new/", status=302, headers={"Location": target})
    http.get(target)
    with pytest.raises(SMMUnexpectedRedirectError) as error:
        connection.create_mission("Coast", "Training")
    assert error.value.resource == "mission"


def test_invalid_resource_objects(connection, http):
    http.get(connection.base_url + "/tokens/current/", json=[])
    with pytest.raises(SMMMalformedDataError):
        connection.get_current_token()
    http.post(connection.base_url + "/organization/", json=[])
    with pytest.raises(SMMParseError):
        connection.create_organization("Team")
