"""Tests for the config flow."""

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.aqua_systems.api import AquaSystemsAuthError, AquaSystemsError
from custom_components.aqua_systems.const import DOMAIN

from .conftest import CREDENTIALS, DEVICES


async def start(hass, data=CREDENTIALS):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=data
    )


async def test_success(hass, client, live):
    result = await start(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == CREDENTIALS


@pytest.mark.parametrize(
    ("effect", "error"),
    [
        (AquaSystemsAuthError, "invalid_auth"),
        (AquaSystemsError, "cannot_connect"),
        (RuntimeError, "unknown"),
        ([[]], "no_devices"),
    ],
)
async def test_errors_then_recovery(hass, client, live, effect, error):
    client.side_effect = effect
    result = await start(hass)
    assert result["errors"] == {"base": error}
    client.side_effect = None
    client.return_value = DEVICES
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_duplicate(hass, entry):
    result = await start(hass, {**CREDENTIALS, "email": "ME@example.com"})
    assert result["reason"] == "already_configured"


async def test_reauth(hass, entry):
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"password": "new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "new"
