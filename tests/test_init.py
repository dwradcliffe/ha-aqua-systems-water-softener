"""Tests for setup, entities, and live updates."""

from datetime import timedelta
from unittest.mock import Mock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.aqua_systems.api import AquaSystemsAuthError, AquaSystemsError
from custom_components.aqua_systems.button import (
    START_REGENERATION,
    StartRegenerationButton,
)
from custom_components.aqua_systems.const import DOMAIN
from custom_components.aqua_systems.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import CREDENTIALS, MAC


def connect(coordinator):
    """Pretend the live connection is up, returning the commands sent."""
    sent = []
    coordinator.live.connected = True
    coordinator.live.publish = Mock(
        side_effect=lambda _mac, data: sent.append(data["command"]) or True
    )
    coordinator._handle_connection(True)
    return sent


async def test_entities(hass, entry):
    assert hass.states.get("sensor.softener_flow_rate").state == "2.5"
    assert hass.states.get("sensor.softener_remaining_capacity").state == "1200.0"
    used = hass.states.get("sensor.softener_water_used_since_regeneration")
    assert used.state == "700.0"
    assert hass.states.get("binary_sensor.softener_cloud_connection").state == "on"
    assert hass.states.get("binary_sensor.softener_low_salt").state == "unknown"
    assert hass.states.get("button.softener_start_regeneration") is None
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (AquaSystemsAuthError, ConfigEntryState.SETUP_ERROR),
        (AquaSystemsError, ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_failures(hass, client, live, error, state):
    client.side_effect = error
    entry = MockConfigEntry(domain=DOMAIN, data=CREDENTIALS)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is state
    assert bool(hass.config_entries.flow.async_progress()) is (
        error is AquaSystemsAuthError
    )


async def test_live_updates(hass, entry):
    coordinator = entry.runtime_data
    assert connect(coordinator) == [112, 220]

    coordinator._handle_message(MAC, {"command": 100, "current-flow": 40})
    assert hass.states.get("sensor.softener_flow_rate").state == "4.0"
    assert hass.states.get("binary_sensor.softener_regeneration").state == "off"

    # A poll must not overwrite fresher live data with the shadow.
    await coordinator.async_refresh()
    assert hass.states.get("sensor.softener_flow_rate").state == "4.0"

    coordinator._handle_message(MAC, {"command": 110, "current-cycle": 0})
    assert hass.states.get("sensor.softener_regeneration_cycle").state == "backwash"
    coordinator._handle_message(MAC, {"command": 300, "Low Salt": True})
    assert hass.states.get("binary_sensor.softener_low_salt").state == "on"

    coordinator.live.connected = False
    coordinator._handle_connection(False)
    assert hass.states.get("binary_sensor.softener_regeneration").state == "unknown"


@pytest.mark.parametrize(("remaining", "expected"), [(1, "200.0"), (5, "unknown")])
async def test_usage_burst(hass, entry, remaining, expected):
    coordinator = entry.runtime_data
    sent = connect(coordinator)
    coordinator._handle_message(MAC, {"command": 204, "Error Count": 0})
    assert sent[-1] == 221
    coordinator._handle_message(
        MAC, {"command": 250, "remaining": 6, "Day 1": {"Usage": 100}}
    )
    coordinator._handle_message(
        MAC, {"command": 250, "remaining": remaining, "Day 2": {"Usage": 300}}
    )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.softener_average_daily_usage").state == expected


async def test_alert_is_restored(hass, client, live):
    mock_restore_cache(hass, [State("binary_sensor.softener_low_salt", "on")])
    entry = MockConfigEntry(domain=DOMAIN, data=CREDENTIALS)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.softener_low_salt").state == "on"


async def test_button(hass, entry):
    coordinator = entry.runtime_data
    button = StartRegenerationButton(coordinator, MAC, START_REGENERATION)
    assert not button.available
    with pytest.raises(HomeAssistantError):
        await button.async_press()

    sent = connect(coordinator)
    await button.async_press()
    assert sent.count(111) == 1
    coordinator._handle_message(MAC, {"command": 110})
    with pytest.raises(HomeAssistantError):
        await button.async_press()
    assert sent.count(111) == 1


async def test_diagnostics_are_redacted(hass, entry):
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert MAC not in text
    assert "secret" not in text
    assert "cap-remain" in text
