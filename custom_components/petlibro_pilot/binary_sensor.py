"""Binärsensoren: offen, online, Deckel blockiert."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PetlibroConfigEntry
from .entity import LitterEntity, PetlibroEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetlibroConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    entities: list[BinarySensorEntity] = []
    for feeder in entry.runtime_data.feeders.values():
        entities += [
            OpenSensor(feeder, "open_state"),
            OnlineSensor(feeder, "online"),
            DoorBlockedSensor(feeder, "door_blocked"),
        ]
    for litter in entry.runtime_data.litters.values():
        entities += [
            LitterProblemSensor(litter, "litter_problem"),
            LitterBinFullSensor(litter, "litter_bin_full"),
            LitterOnlineSensor(litter, "litter_online"),
        ]
    async_add_entities(entities)


class OpenSensor(PetlibroEntity, BinarySensorEntity):
    """Offen laut Petlibro Pilot (oder laut Gerät, falls es das meldet)."""

    _attr_device_class = BinarySensorDeviceClass.OPENING

    @property
    def is_on(self) -> bool:
        if self.feeder.is_open:
            return True
        return bool(self.feeder.real.get("barnDoorState", False))


class OnlineSensor(PetlibroEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        real = self.feeder.real
        if "online" in real:
            return bool(real["online"])
        return bool(self.feeder.device.get("online", False))


class DoorBlockedSensor(PetlibroEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        return bool(self.feeder.real.get("barnDoorError", False))


class LitterProblemSensor(LitterEntity, BinarySensorEntity):
    """An, wenn das Klo ein Problem meldet (z. B. Abfalleimer voll, angehalten)."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool:
        return self.litter.problem is not None

    @property
    def extra_state_attributes(self) -> dict:
        return {"meldung": self.litter.problem, "angehalten": self.litter.stopped}


class LitterBinFullSensor(LitterEntity, BinarySensorEntity):
    _attr_icon = "mdi:delete-alert"

    @property
    def is_on(self) -> bool:
        return self.litter.bin_full

    @property
    def extra_state_attributes(self) -> dict:
        return {"eingesetzt": self.litter.bin_in_place}


class LitterOnlineSensor(LitterEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        return self.litter.online
