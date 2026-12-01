"""Schalter: alle Zeitpläne an/aus und jeder Zeitplan einzeln."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PetlibroConfigEntry
from .entity import LitterEntity, PetlibroEntity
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
    for litter in data.litters.values():
        entities += [
            DeodorizationSwitch(litter, "litter_deodorization"),
            AutoCleanSwitch(litter, "litter_auto_clean"),
        ]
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


class DeodorizationSwitch(LitterEntity, SwitchEntity):
    _attr_icon = "mdi:air-filter"

    @property
    def is_on(self) -> bool:
        return self.litter.deodorization_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"modus": self.litter.deodorization_mode}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.litter.async_set_deodorization(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.litter.async_set_deodorization(False)


class AutoCleanSwitch(LitterEntity, SwitchEntity):
    """Automatisch reinigen nach jedem Toilettengang (cleanMode AUTO/MANUAL)."""

    _attr_icon = "mdi:robot-vacuum"

    @property
    def available(self) -> bool:
        return super().available and self.litter.auto_clean is not None

    @property
    def is_on(self) -> bool:
        return bool(self.litter.auto_clean)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"verzoegerung_s": self.litter.settings.get("autoDelaySec")}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.litter.async_set_auto_clean(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.litter.async_set_auto_clean(False)
