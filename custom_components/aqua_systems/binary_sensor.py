"""Binary sensors for Aqua Systems."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import AquaSystemsConfigEntry
from .entity import AquaSystemsEntity
from .protocol import SoftenerState


@dataclass(frozen=True, kw_only=True)
class AquaSystemsBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a binary sensor."""

    value: Callable[[SoftenerState], bool | None]


PARALLEL_UPDATES = 0


def _any_alert(*names: str) -> Callable[[SoftenerState], bool | None]:
    def value(state: SoftenerState) -> bool | None:
        known = [state.alerts[name] for name in names if name in state.alerts]
        return any(known) if known else None

    return value


STATES = (
    AquaSystemsBinarySensorDescription(
        key="online",
        translation_key="online",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda s: None if s.status is None else s.status == "online",
    ),
    AquaSystemsBinarySensorDescription(
        key="regenerating",
        translation_key="regenerating",
        device_class=BinarySensorDeviceClass.RUNNING,
        value=lambda s: s.regenerating,
    ),
)
ALERTS = (
    AquaSystemsBinarySensorDescription(
        key="low_salt",
        translation_key="low_salt",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value=_any_alert("low_salt"),
    ),
    AquaSystemsBinarySensorDescription(
        key="no_draw",
        translation_key="no_draw",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value=_any_alert("no_draw"),
    ),
    AquaSystemsBinarySensorDescription(
        key="low_battery",
        device_class=BinarySensorDeviceClass.BATTERY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_any_alert("low_battery", "low_lithium"),
    ),
    AquaSystemsBinarySensorDescription(
        key="service_due",
        translation_key="service_due",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_any_alert("service_time", "service_gallons"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaSystemsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors."""
    coordinator = entry.runtime_data
    for mac in coordinator.data:
        async_add_entities(
            [
                *(AquaSystemsBinarySensor(coordinator, mac, d) for d in STATES),
                *(AquaSystemsAlertSensor(coordinator, mac, d) for d in ALERTS),
            ]
        )


class AquaSystemsBinarySensor(AquaSystemsEntity, BinarySensorEntity):
    """A softener binary sensor."""

    entity_description: AquaSystemsBinarySensorDescription

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.value(self.softener)


class AquaSystemsAlertSensor(AquaSystemsBinarySensor, RestoreEntity):
    """An alert, which the valve sends as an event rather than a state.

    The last known value is restored so that a restart does not lose it.
    """

    _restored: bool | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the last alert."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in (STATE_ON, STATE_OFF):
            self._restored = last.state == STATE_ON

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        value = super().is_on
        return self._restored if value is None else value
