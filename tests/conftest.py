"""Shared HTTP fixtures for client tests."""

import pytest
import responses

from smm_client import SMMConnection
from smm_client.assets import SMMAsset


@pytest.fixture
def http():
    with responses.RequestsMock() as mock:
        yield mock


@pytest.fixture
def connection():
    client = SMMConnection("https://smm.example.org/map", token="example")
    with client.session:
        yield client


@pytest.fixture
def asset(connection):
    return SMMAsset(connection, 7, "Rescue")
