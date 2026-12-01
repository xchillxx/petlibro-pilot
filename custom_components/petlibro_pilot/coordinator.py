"""Regelmäßiger Abruf der Gerätedaten aus der Petlibro-Cloud."""

from __future__ import annotations

from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PetlibroApi, PetlibroAuthError, PetlibroError
from .const import DOMAIN, EXTRA_INTERVAL, UPDATE_INTERVAL
from .feeder import is_wet_feeder
from .litter import is_litter_box

_LOGGER = logging.getLogger(__name__)


class PetlibroCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """data = {serial: {...}} – Wet Feeder ("kind": "feeder") und Katzenklos ("kind": "litter").

    Wet Feeder: device, real, plan, extra, work. Katzenklo: device, real, data_real,
    settings, work.

    `extra` (Fressstatistik, Arbeitsprotokoll, Ereignisse) wird nur alle paar Minuten
    geholt; Fehler dort stören den normalen Abruf nicht.
    """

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
        self.poll_count = 0
        self._extra: dict[str, dict[str, Any]] = {}
        self._extra_at: dict[str, float] = {}
        self._work: dict[str, Any] = {}
        # Ob das Arbeitsprotokoll beim letzten Abruf geladen werden konnte
        self.work_ok: dict[str, bool] = {}
        self._settings: dict[str, dict] = {}
        self._settings_at: dict[str, float] = {}

    async def _async_update_data(self) -> dict[str, dict]:
        try:
            devices = await self.api.list_devices()
            result: dict[str, dict] = {}
            others: list[dict] = []
            for device in devices:
                serial = device.get("deviceSn")
                if not serial:
                    continue
                if is_litter_box(device):
                    result[serial] = await self._fetch_litter(serial, device)
                    continue
                if not is_wet_feeder(device):
                    others.append(device)
                    continue
                real = await self.api.real_info(serial)
                plan = await self.api.wet_plan(serial)
                extra = await self._fetch_extra(serial)
                work = await self._fetch_work(serial)
                result[serial] = {
                    "kind": "feeder",
                    "device": device,
                    "real": real,
                    "plan": plan,
                    "extra": extra,
                    "work": work,
                }
            self.other_devices = others
            self.poll_count += 1
            return result
        except PetlibroAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PetlibroError as err:
            raise UpdateFailed(str(err)) from err

    async def _fetch_extra(self, serial: str) -> dict[str, Any]:
        now = time.monotonic()
        last = self._extra_at.get(serial)
        if last is not None and now - last < EXTRA_INTERVAL.total_seconds():
            return self._extra.get(serial, {})
        self._extra_at[serial] = now
        calls = {
            "grain": lambda: self.api.grain_status(serial),
            "events": lambda: self.api.device_events(serial),
        }
        extra: dict[str, Any] = {"errors": {}}
        for key, call in calls.items():
            try:
                extra[key] = await call()
            except PetlibroAuthError:
                raise
            except PetlibroError as err:
                extra["errors"][key] = str(err)
                _LOGGER.debug("%s: Zusatzdaten %s nicht verfügbar: %s", serial, key, err)
        self._extra[serial] = extra
        return extra

    def force_extra(self, serial: str) -> None:
        """Zusatzdaten/Einstellungen beim nächsten Abruf neu holen."""
        self._extra_at.pop(serial, None)
        self._settings_at.pop(serial, None)

    async def _fetch_litter(self, serial: str, device: dict) -> dict[str, Any]:
        real = await self.api.real_info(serial)
        try:
            data_real = await self.api.data_real_info(serial)
        except PetlibroAuthError:
            raise
        except PetlibroError as err:
            _LOGGER.debug("%s: data/realInfo nicht verfügbar: %s", serial, err)
            data_real = {}
        now = time.monotonic()
        last = self._settings_at.get(serial)
        if last is None or now - last >= EXTRA_INTERVAL.total_seconds():
            self._settings_at[serial] = now
            try:
                self._settings[serial] = await self.api.attribute_settings(serial)
            except PetlibroAuthError:
                raise
            except PetlibroError as err:
                _LOGGER.debug("%s: Einstellungen nicht verfügbar: %s", serial, err)
        return {
            "kind": "litter",
            "device": device,
            "real": real,
            "data_real": data_real,
            "settings": self._settings.get(serial, {}),
            "work": await self._fetch_work(serial),
        }

    def serials(self, kind: str) -> list[str]:
        return [sn for sn, d in (self.data or {}).items() if d.get("kind") == kind]

    async def _fetch_work(self, serial: str) -> Any:
        """Arbeitsprotokoll der letzten 2 Tage (bei jedem Abruf, für den Deckelzustand)."""
        end = int(time.time() * 1000)
        start = end - int(timedelta(days=2).total_seconds() * 1000)
        try:
            self._work[serial] = await self.api.work_records(serial, start, end)
            self.work_ok[serial] = True
        except PetlibroAuthError:
            raise
        except PetlibroError as err:
            self.work_ok[serial] = False
            _LOGGER.debug("%s: Arbeitsprotokoll nicht verfügbar: %s", serial, err)
        return self._work.get(serial, [])

    def update_real(self, serial: str, real: dict) -> None:
        if self.data and serial in self.data:
            self.data[serial]["real"] = real

    def update_plan(self, serial: str, plan: dict) -> None:
        if self.data and serial in self.data:
            self.data[serial]["plan"] = plan
