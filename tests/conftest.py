"""Shared HTTP fixtures for client tests."""

import pytest
import responses

from smm_client import SMMConnection


@pytest.fixture
def http():
    with responses.RequestsMock() as mock:
        yield mock


@pytest.fixture
def connection():
    client = SMMConnection("https://smm.example.org/map", token="example")
    with client.session:
        yield client
