"""Sensors for Aqua Systems."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTime,
    UnitOfVolume,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AquaSystemsConfigEntry
from .entity import AquaSystemsEntity
from .protocol import CYCLE_IDLE, CYCLES, SoftenerState

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class AquaSystemsSensorDescription(SensorEntityDescription):
    """Describes a sensor."""

    value: Callable[[SoftenerState], float | str | None]


SENSORS = (
    AquaSystemsSensorDescription(
        key="flow_rate",
        translation_key="flow_rate",
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        native_unit_of_measurement=UnitOfVolumeFlowRate.GALLONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value=lambda s: s.flow_rate,
    ),
    AquaSystemsSensorDescription(
        key="remaining_capacity",
        translation_key="remaining_capacity",
        device_class=SensorDeviceClass.VOLUME_STORAGE,
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=lambda s: s.remaining_capacity,
    ),
    AquaSystemsSensorDescription(
        # Drops to zero at each regeneration, which total_increasing allows for.
        key="used_since_regeneration",
        translation_key="used_since_regeneration",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        value=lambda s: s.used_since_regeneration,
    ),
    AquaSystemsSensorDescription(
        key="days_since_regeneration",
        translation_key="days_since_regeneration",
        native_unit_of_measurement=UnitOfTime.DAYS,
        suggested_display_precision=0,
        value=lambda s: s.days_since_regeneration,
    ),
    AquaSystemsSensorDescription(
        key="max_capacity",
        translation_key="max_capacity",
        device_class=SensorDeviceClass.VOLUME_STORAGE,
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
        value=lambda s: s.max_capacity,
    ),
    AquaSystemsSensorDescription(
        key="days_remaining",
        translation_key="days_remaining",
        native_unit_of_measurement=UnitOfTime.DAYS,
        suggested_display_precision=0,
        value=lambda s: s.days_remaining,
    ),
    AquaSystemsSensorDescription(
        key="average_daily_usage",
        translation_key="average_daily_usage",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=lambda s: s.average_daily_usage,
    ),
    AquaSystemsSensorDescription(
        key="peak_daily_usage",
        translation_key="peak_daily_usage",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=lambda s: s.peak_daily_usage,
    ),
    AquaSystemsSensorDescription(
        key="regeneration_cycle",
        translation_key="regeneration_cycle",
        device_class=SensorDeviceClass.ENUM,
        options=[CYCLE_IDLE, *CYCLES.values()],
        value=lambda s: s.cycle,
    ),
    AquaSystemsSensorDescription(
        # No unit: the portal never displays this, so it is unconfirmed.
        key="regeneration_remaining",
        translation_key="regeneration_remaining",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value=lambda s: s.regeneration_remaining,
    ),
    AquaSystemsSensorDescription(
        key="peak_flow",
        translation_key="peak_flow",
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        native_unit_of_measurement=UnitOfVolumeFlowRate.GALLONS_PER_MINUTE,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
        value=lambda s: s.peak_flow,
    ),
    AquaSystemsSensorDescription(
        key="error_count",
        translation_key="error_count",
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
        value=lambda s: s.error_count,
    ),
    AquaSystemsSensorDescription(
        key="last_error",
        translation_key="last_error",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda s: s.last_error,
    ),
    AquaSystemsSensorDescription(
        key="rssi",
        translation_key="rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
        value=lambda s: s.rssi,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaSystemsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    async_add_entities(
        AquaSystemsSensor(entry.runtime_data, mac, description)
        for mac in entry.runtime_data.data
        for description in SENSORS
    )


class AquaSystemsSensor(AquaSystemsEntity, SensorEntity):
    """A softener sensor."""

    entity_description: AquaSystemsSensorDescription

    @property
    def native_value(self) -> float | str | None:
        """Return the value."""
        return self.entity_description.value(self.softener)
