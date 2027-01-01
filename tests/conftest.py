"""Fixtures. Payloads are synthetic, modelled on the portal's own parsing code."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aqua_systems.const import DOMAIN

MAC = "AABBCCDDEEFF"
CREDENTIALS = {"email": "me@example.com", "password": "secret"}
DEVICES = [
    {
        "macAddress": MAC,
        "nickname": "Softener",
        "equipment": "Smart Choice GenII",
        "serialNumber": "123",
        "status": "offline",
    }
]
SHADOW = {
    "macAddress": MAC,
    "shadowData": {
        "state": {
            "reported": {
                "command": 100,
                "current-flow": 25,
                "cap-max": 1900,
                "cap-remain": 1200,
                "day-remain": 3,
                "rssi": -65,
            }
        },
        "timestamp": 1,
    },
}


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Load custom integrations."""


@pytest.fixture
def client():
    """Replace the API calls."""
    base = "custom_components.aqua_systems.api.AquaSystemsClient"
    with (
        patch(f"{base}.get_devices", AsyncMock(return_value=DEVICES)) as devices,
        patch(f"{base}.get_statuses", AsyncMock(return_value={MAC: "online"})),
        patch(f"{base}.get_shadow", AsyncMock(return_value=SHADOW)),
    ):
        yield devices


@pytest.fixture
def live():
    """Keep the live connection from touching the network."""
    with patch(
        "custom_components.aqua_systems.live.LiveConnection.run", AsyncMock()
    ) as run:
        yield run


@pytest.fixture
async def entry(hass, client, live):
    """Set up the integration."""
    hass.config.units = US_CUSTOMARY_SYSTEM
    entry = MockConfigEntry(
        domain=DOMAIN, data=CREDENTIALS, unique_id=CREDENTIALS["email"]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
