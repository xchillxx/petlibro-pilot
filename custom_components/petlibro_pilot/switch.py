"""Schalter: alle Zeitpläne an/aus und jeder Zeitplan einzeln."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PetlibroConfigEntry
from .entity import PetlibroEntity
from .feeder import WetFeeder
from .schedule import Schedule


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetlibroConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    entities: list[SwitchEntity] = []
    for feeder in data.feeders.values():
        entities.append(SchedulesSwitch(feeder, "schedules"))
        entities += [ScheduleSwitch(feeder, s) for s in data.schedules_for(feeder.serial)]
    async_add_entities(entities)


class SchedulesSwitch(PetlibroEntity, SwitchEntity):
    _attr_icon = "mdi:calendar-clock"

    @property
    def is_on(self) -> bool:
        return self.feeder.schedules_enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.feeder.schedules_enabled = True
        self.feeder.save()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.feeder.schedules_enabled = False
        self.feeder.save()


class ScheduleSwitch(PetlibroEntity, SwitchEntity):
    _attr_icon = "mdi:calendar-check"

    def __init__(self, feeder: WetFeeder, schedule: Schedule) -> None:
        super().__init__(feeder, f"schedule_{schedule.id}")
        self.schedule = schedule
        self._attr_translation_key = None
        self._attr_name = f"Zeitplan {schedule.name}"

    @property
    def is_on(self) -> bool:
        return self.feeder.schedule_enabled.get(self.schedule.id, True)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {**self.schedule.to_dict(), "beschreibung": self.schedule.describe()}

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.feeder.schedule_enabled[self.schedule.id] = True
        self.feeder.save()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.feeder.schedule_enabled[self.schedule.id] = False
        self.feeder.save()
