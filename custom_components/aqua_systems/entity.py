"""Base entity for Aqua Systems."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import AquaSystemsCoordinator
from .protocol import SoftenerState


class AquaSystemsEntity(CoordinatorEntity[AquaSystemsCoordinator]):
    """An entity belonging to one softener."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: AquaSystemsCoordinator,
        mac: str,
        description: EntityDescription,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._mac = mac
        self._attr_unique_id = f"{mac}_{description.key}"
        info = self.softener.info
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, mac)},
            manufacturer=MANUFACTURER,
            name=info.get("nickname") or "Water softener",
            model=info.get("equipment") or None,
            serial_number=info.get("serialNumber") or None,
            configuration_url="https://wifi.ilovemywater.com/",
        )

    @property
    def softener(self) -> SoftenerState:
        """Return this softener's state."""
        return self.coordinator.data[self._mac]

    @property
    def available(self) -> bool:
        """Return whether the softener is still on the account."""
        return super().available and self._mac in self.coordinator.data
