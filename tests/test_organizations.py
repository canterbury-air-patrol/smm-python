"""Organization membership and asset assignment."""

import pytest
from responses.matchers import urlencoded_params_matcher

from smm_client.connection import SMMUser
from smm_client.organizations import SMMOrganization
from smm_client.types import SMMMalformedDataError, SMMMissingKeyError

HISTORY = {"added": "Monday", "added_by": "Sam", "removed": None, "removed_by": None}


@pytest.fixture
def team(connection):
    return SMMOrganization(connection, 3, "Team")


def test_members(team, http):
    url = team.connection.base_url + "/organization/3/"
    user = SMMUser(8, "alex")
    http.post(url + "user/alex/", match=[urlencoded_params_matcher({"role": "A"})])
    team.add_member(user, role="A")
    http.get(url, json={"members": [{"user": "alex", "role": "A", **HISTORY}]})
    (member,) = team.get_members()
    assert member.organization is team
    assert (member.username, member.role, member.added_by) == ("alex", "A", "Sam")
    http.delete(url + "user/alex/")
    team.remove_member(user)


def test_assets(team, http, asset):
    url = team.connection.base_url + "/organization/3/assets/"
    http.post(url + "7/")
    team.add_asset(asset)
    http.get(url, json={"assets": [{"asset": {"id": 7, "name": "Rescue"}, **HISTORY}]})
    (assignment,) = team.get_assets()
    assert assignment.organization is team
    assert (assignment.asset.id, assignment.asset.name) == (asset.id, asset.name)
    assert assignment.removed is None
    http.delete(url + "7/")
    team.remove_asset(asset)


@pytest.mark.parametrize(
    ("method", "path", "key"), [("get_assets", "assets/", "assets"), ("get_members", "", "members")]
)
def test_invalid_organization_response(team, http, method, path, key):
    url = team.connection.base_url + "/organization/3/" + path
    fetch = getattr(team, method)
    http.get(url, json={})
    with pytest.raises(SMMMissingKeyError):
        fetch()
    http.get(url, json={key: [{}]})
    with pytest.raises(SMMMalformedDataError):
        fetch()
    invalid: object
    for invalid in (None, [None], {}):
        http.get(url, json={key: invalid})
        with pytest.raises(SMMMalformedDataError):
            fetch()
