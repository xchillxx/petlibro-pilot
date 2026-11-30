"""Knöpfe: gewählte Kachel öffnen, schließen, eine Kachel weiterdrehen."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PetlibroConfigEntry
from .entity import PetlibroEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetlibroConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    entities = []
    for feeder in entry.runtime_data.feeders.values():
        entities += [
            OpenButton(feeder, "open"),
            CloseButton(feeder, "close"),
            RotateButton(feeder, "rotate"),
            SoundButton(feeder, "sound"),
        ]
    async_add_entities(entities)


class OpenButton(PetlibroEntity, ButtonEntity):
    _attr_icon = "mdi:bowl-mix"

    async def async_press(self) -> None:
        await self.feeder.async_open(
            self.feeder.manual_plate, self.feeder.manual_duration, source="knopf"
        )


class CloseButton(PetlibroEntity, ButtonEntity):
    _attr_icon = "mdi:bowl-outline"

    async def async_press(self) -> None:
        await self.feeder.async_close(source="knopf")


class RotateButton(PetlibroEntity, ButtonEntity):
    _attr_icon = "mdi:rotate-left"

    async def async_press(self) -> None:
        await self.feeder.async_rotate_one()


class SoundButton(PetlibroEntity, ButtonEntity):
    _attr_icon = "mdi:bell-ring-outline"

    async def async_press(self) -> None:
        await self.feeder.async_feed_audio()
