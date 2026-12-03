"""Knöpfe: gewählte Kachel öffnen, schließen, eine Kachel weiterdrehen."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    entities = []
    for feeder in entry.runtime_data.feeders.values():
        entities += [
            OpenButton(feeder, "open"),
            CloseButton(feeder, "close"),
            RotateButton(feeder, "rotate"),
            SoundButton(feeder, "sound"),
            RefillButton(feeder, "refill_all", None),
            *(RefillButton(feeder, f"refill_{p}", p) for p in (1, 2, 3)),
        ]
    for litter in entry.runtime_data.litters.values():
        entities += [
            LitterCommandButton(litter, "litter_clean", "CLEAN", "mdi:broom"),
            LitterEmptyButton(litter, "litter_empty", "EMPTY", "mdi:delete-alert"),
            LitterCommandButton(litter, "litter_leveling", "LEVELING", "mdi:waves"),
            LitterCommandButton(litter, "litter_stop", "STOP", "mdi:stop-circle-outline"),
            LitterCommandButton(litter, "litter_vacuum", "VACUUM", "mdi:air-purifier"),
            LitterResetButton(litter, "litter_reset_cleaning", "cleaning"),
            LitterResetButton(litter, "litter_reset_filter", "filter"),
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


class LitterCommandButton(LitterEntity, ButtonEntity):
    def __init__(self, litter, key: str, action: str, icon: str) -> None:
        super().__init__(litter, key)
        self._action = action
        self._attr_icon = icon

    async def async_press(self) -> None:
        await self.litter.async_command(self._action)


class LitterResetButton(LitterEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:restore"

    def __init__(self, litter, key: str, what: str) -> None:
        super().__init__(litter, key)
        self._what = what

    async def async_press(self) -> None:
        await self.litter.async_reset(self._what)


class LitterEmptyButton(LitterCommandButton):
    """Kippt die komplette Streu aus – nur bei den Einstellungen, nicht bei den Bedienknöpfen."""

    _attr_entity_category = EntityCategory.CONFIG


class RefillButton(PetlibroEntity, ButtonEntity):
    """Schale neu befüllt: Fresszeit dieser Schale beginnt wieder bei 0."""

    _attr_icon = "mdi:bowl-mix-outline"

    def __init__(self, feeder, key: str, plate: int | None) -> None:
        super().__init__(feeder, key)
        self._plate = plate

    async def async_press(self) -> None:
        self.feeder.mark_refilled(self._plate)
