"""Gemeinsame Basis der Entitäten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PetlibroCoordinator
from .feeder import WetFeeder
from .litter import LitterBox


class PetlibroEntity(CoordinatorEntity[PetlibroCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, feeder: WetFeeder, key: str) -> None:
        super().__init__(feeder.coordinator)
        self.feeder = feeder
        self._attr_unique_id = f"{feeder.serial}_{key}"
        self._attr_translation_key = key
        device = feeder.device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, feeder.serial)},
            name=feeder.name,
            manufacturer="PETLIBRO",
            model=device.get("productName") or "Wet Feeder",
            model_id=device.get("productIdentifier"),
            sw_version=device.get("softwareVersion"),
            hw_version=device.get("hardwareVersion"),
            serial_number=feeder.serial,
        )

    @property
    def available(self) -> bool:
        return super().available and self.feeder.serial in (self.coordinator.data or {})


class LitterEntity(CoordinatorEntity[PetlibroCoordinator]):
    """Basis für Entitäten des Katzenklos."""

    _attr_has_entity_name = True

    def __init__(self, litter: LitterBox, key: str) -> None:
        super().__init__(litter.coordinator)
        self.litter = litter
        self._attr_unique_id = f"{litter.serial}_{key}"
        self._attr_translation_key = key
        device = litter.device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, litter.serial)},
            name=litter.name,
            manufacturer="PETLIBRO",
            model=device.get("productName") or "Smart Litter Box",
            model_id=device.get("productIdentifier"),
            sw_version=device.get("softwareVersion"),
            hw_version=device.get("hardwareVersion"),
            serial_number=litter.serial,
        )

    @property
    def available(self) -> bool:
        return super().available and self.litter.serial in (self.coordinator.data or {})
