"""Tests for the API client."""

import json

import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.aqua_systems.api import (
    BASE_URL,
    AquaSystemsAuthError,
    AquaSystemsClient,
    AquaSystemsError,
)

from .conftest import DEVICES

LOGIN = f"{BASE_URL}/api/Auth/login"
DEVICE_URL = f"{BASE_URL}/api/Devices"


@pytest.fixture
def api(hass, aioclient_mock):
    return AquaSystemsClient(async_get_clientsession(hass), "me@example.com", "pw")


def logins(mock):
    return sum(str(call[1]) == LOGIN for call in mock.mock_calls)


async def test_token_is_reused(api, aioclient_mock):
    aioclient_mock.post(
        LOGIN, json={"token": "t", "expiresAt": "2099-01-01T00:00:00.1234567Z"}
    )
    aioclient_mock.get(DEVICE_URL, json=DEVICES)
    assert await api.get_devices() == DEVICES
    await api.get_devices()
    assert logins(aioclient_mock) == 1
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "Bearer t"


async def test_expired_token_is_replaced(api, aioclient_mock):
    aioclient_mock.post(LOGIN, json={"token": "t", "expiresAt": "2020-01-01T00:00:00"})
    aioclient_mock.get(DEVICE_URL, json={"valves": DEVICES})
    await api.get_devices()
    assert await api.get_devices() == DEVICES
    assert logins(aioclient_mock) == 2


async def test_rejected_token_retries_once(api, aioclient_mock):
    aioclient_mock.post(LOGIN, json={"token": "t"})
    aioclient_mock.get(DEVICE_URL, status=401)
    with pytest.raises(AquaSystemsError) as err:
        await api.get_devices()
    assert not isinstance(err.value, AquaSystemsAuthError)
    assert logins(aioclient_mock) == 2


async def test_bad_credentials(api, aioclient_mock):
    aioclient_mock.post(
        LOGIN, status=401, json={"success": False, "message": "Invalid credentials"}
    )
    with pytest.raises(AquaSystemsAuthError):
        await api.get_devices()


async def test_server_error_is_not_an_auth_error(api, aioclient_mock):
    aioclient_mock.post(LOGIN, status=503)
    with pytest.raises(AquaSystemsError) as err:
        await api.get_devices()
    assert not isinstance(err.value, AquaSystemsAuthError)


@pytest.mark.parametrize(
    "body",
    [
        "wss://h/mqtt?a=b",
        json.dumps("wss://h/mqtt?a=b"),
        json.dumps({"url": "wss://h/mqtt?a=b"}),
        json.dumps({"websocketUrl": "wss://h/mqtt?a=b"}),
    ],
)
async def test_websocket_url(api, aioclient_mock, body):
    aioclient_mock.post(LOGIN, json={"token": "t"})
    aioclient_mock.get(f"{DEVICE_URL}/websocket-url", text=body)
    assert await api.get_websocket_url() == "wss://h/mqtt?a=b"
