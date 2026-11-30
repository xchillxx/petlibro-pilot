"""Auswahl der Kachel für „Öffnen“."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PetlibroConfigEntry
from .const import PLATES
from .entity import PetlibroEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetlibroConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(PlateSelect(f, "plate") for f in entry.runtime_data.feeders.values())


class PlateSelect(PetlibroEntity, SelectEntity):
    _attr_icon = "mdi:numeric"
    _attr_options = [str(p) for p in PLATES]

    @property
    def current_option(self) -> str:
        return str(self.feeder.manual_plate)

    async def async_select_option(self, option: str) -> None:
        self.feeder.manual_plate = int(option)
        self.feeder.save()
