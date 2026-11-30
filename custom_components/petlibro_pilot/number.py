"""Öffnungsdauer für „Öffnen“."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PetlibroConfigEntry
from .const import MAX_DURATION_MIN, MIN_DURATION_MIN
from .entity import PetlibroEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetlibroConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(DurationNumber(f, "duration") for f in entry.runtime_data.feeders.values())


class DurationNumber(PetlibroEntity, NumberEntity):
    _attr_icon = "mdi:timer-outline"
    _attr_native_min_value = MIN_DURATION_MIN
    _attr_native_max_value = MAX_DURATION_MIN
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> int:
        return self.feeder.manual_duration

    async def async_set_native_value(self, value: float) -> None:
        self.feeder.manual_duration = int(value)
        self.feeder.save()
