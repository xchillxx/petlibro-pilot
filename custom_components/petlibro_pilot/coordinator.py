"""Regelmäßiger Abruf der Gerätedaten aus der Petlibro-Cloud."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PetlibroApi, PetlibroAuthError, PetlibroError
from .const import DOMAIN, UPDATE_INTERVAL
from .feeder import is_wet_feeder

_LOGGER = logging.getLogger(__name__)


class PetlibroCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """data = {serial: {"device": {...}, "real": {...}, "plan": {...}}} – nur Wet Feeder."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: PetlibroApi) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            config_entry=entry,
        )
        self.api = api
        self.other_devices: list[dict] = []

    async def _async_update_data(self) -> dict[str, dict]:
        try:
            devices = await self.api.list_devices()
            result: dict[str, dict] = {}
            others: list[dict] = []
            for device in devices:
                serial = device.get("deviceSn")
                if not serial:
                    continue
                if not is_wet_feeder(device):
                    others.append(device)
                    continue
                real = await self.api.real_info(serial)
                plan = await self.api.wet_plan(serial)
                result[serial] = {"device": device, "real": real, "plan": plan}
            self.other_devices = others
            return result
        except PetlibroAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PetlibroError as err:
            raise UpdateFailed(str(err)) from err

    def update_real(self, serial: str, real: dict) -> None:
        if self.data and serial in self.data:
            self.data[serial]["real"] = real

    def update_plan(self, serial: str, plan: dict) -> None:
        if self.data and serial in self.data:
            self.data[serial]["plan"] = plan
