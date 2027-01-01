"""Buttons for Aqua Systems."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import AquaSystemsConfigEntry
from .entity import AquaSystemsEntity

PARALLEL_UPDATES = 1

# Disabled by default: this runs a real cycle that uses water and salt.
START_REGENERATION = ButtonEntityDescription(
    key="start_regeneration",
    translation_key="start_regeneration",
    entity_registry_enabled_default=False,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaSystemsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up buttons."""
    async_add_entities(
        StartRegenerationButton(entry.runtime_data, mac, START_REGENERATION)
        for mac in entry.runtime_data.data
    )


class StartRegenerationButton(AquaSystemsEntity, ButtonEntity):
    """Starts a regeneration."""

    @property
    def available(self) -> bool:
        """Return whether a command could be sent."""
        return super().available and self.coordinator.live_connected

    async def async_press(self) -> None:
        """Start a regeneration."""
        if self.softener.regenerating:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="already_regenerating"
            )
        if not self.coordinator.start_regeneration(self._mac):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_connected"
            )
