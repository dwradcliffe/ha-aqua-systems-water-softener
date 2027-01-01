"""Diagnostics for Aqua Systems."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import AquaSystemsConfigEntry

TO_REDACT = {
    "mac",
    "macAddress",
    "nickname",
    "serialNumber",
    "userName",
    "userEmail",
    "email",
    "userId",
    "address",
    "phone",
    "phoneNumber",
    "clientToken",
    "Contact Name",
    "Contact Number",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AquaSystemsConfigEntry
) -> dict[str, Any]:
    """Return diagnostics, including raw payloads to help confirm field meanings."""
    coordinator = entry.runtime_data
    return {
        "live_connected": coordinator.live_connected,
        "softeners": [
            {
                "state": async_redact_data(asdict(state), TO_REDACT),
                "raw": async_redact_data(coordinator.raw.get(mac, {}), TO_REDACT),
            }
            for mac, state in coordinator.data.items()
        ],
    }
