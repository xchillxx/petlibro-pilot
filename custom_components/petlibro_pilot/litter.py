"""Katzenklo (PETLIBRO Luma Smart Litter Box, PLLB001): Zustand, Toilettengänge, Befehle.

Datenquellen (wie die App):
- device/device/realInfo – online, runningState, deviceStoppedWorking, Abfalleimer,
  Streu (weightPercent), Wartungstage
- data/data/realInfo – exceptionMessage, doorState, filter-/clean-/matState, Matte,
  Geruchsneutralisierung
- device/setting/getAttributeSetting – cleanMode, deodorizationModeSwitch …
- device/workRecord/list – Protokoll (Toilettengänge, Reinigungen, Meldungen) mit
  fertigem deutschem Text in `content`
Befehle über device/device/execCmdService (action CLEAN, EMPTY, LEVELING, STOP, VACUUM).
"""

from __future__ import annotations

from datetime import datetime
import json
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from . import records as records_mod
from .api import PetlibroApi, PetlibroError
from .const import DOMAIN, EVENT_LITTER

if TYPE_CHECKING:
    from .coordinator import PetlibroCoordinator

_LOGGER = logging.getLogger(__name__)

# Befehle (execCmdService) mit Klartext für Meldungen
COMMANDS = {
    "CLEAN": "Reinigen",
    # EMPTY kippt die komplette Streu in den Abfallbehälter (Streu wechseln)!
    "EMPTY": "Streu komplett ausleeren",
    "LEVELING": "Streu ebnen",
    "STOP": "Stopp",
    "VACUUM": "Luftreinigung",
}

LITTER_STATUS = ["bereit", "arbeitet", "angehalten", "offline"]

# Wörter in eventType, die einen Toilettengang kennzeichnen
# Luma (12/2026): POTTY_RECORD / PET_POTTY_RECORD_EVENT, params {petName, seconds}
_VISIT_WORDS = ("POTTY", "TOILET", "EXCRETION", "PET_LEAVE", "PET_USE", "PET_DETECT_LEAVE")
_CLEAN_WORDS = ("CLEAN",)


def is_litter_box(device: dict) -> bool:
    ident = str(device.get("productIdentifier") or "").upper()
    name = str(device.get("productName") or "").lower()
    return ident.startswith("PLLB") or "litter" in name


def _params(record: dict[str, Any]) -> dict[str, Any]:
    params = record.get("params")
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except ValueError:
            return {}
    return params if isinstance(params, dict) else {}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = "".join(c for c in value if c.isdigit() or c in ".,").replace(",", ".")
        try:
            return float(text) if text else None
        except ValueError:
            return None
    return None


def is_visit(record: dict[str, Any]) -> bool:
    event = f"{record.get('eventType') or ''} {record.get('type') or ''}".upper()
    return any(word in event for word in _VISIT_WORDS)


def is_air(record: dict[str, Any]) -> bool:
    return "AIR_PURIF" in str(record.get("eventType") or "").upper()


def is_clean(record: dict[str, Any]) -> bool:
    event = str(record.get("eventType") or "").upper()
    return any(word in event for word in _CLEAN_WORDS) and not is_visit(record)


def describe_visit(record: dict[str, Any]) -> dict[str, Any]:
    params = _params(record)
    seconds = None
    for key in ("seconds", "duration", "useTime", "toiletTime", "time"):
        if key in params:
            seconds = records_mod.parse_seconds(params[key])
            if seconds is not None:
                break
    weight = None
    for key in ("weight", "petWeight", "catWeight"):
        if key in params:
            weight = _number(params[key])
            if weight is not None:
                break
    return {
        "um": records_mod.record_time(record).isoformat(),
        "sekunden": seconds,
        "gewicht": weight,
        "katze": params.get("petName"),
        "text": record.get("content"),
        "typ": record.get("eventType"),
    }


class LitterBox:
    """Ein Katzenklo; Daten kommen aus dem gemeinsamen Coordinator."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: PetlibroApi,
        coordinator: PetlibroCoordinator,
        serial: str,
    ) -> None:
        self.hass = hass
        self.api = api
        self.coordinator = coordinator
        self.serial = serial
        self.last_error: str | None = None
        self._seen_poll = -1
        self._last_problem: str | None = None
        self._last_visit_ms: int | None = None

    # --- Rohdaten -------------------------------------------------------------

    @property
    def _bundle(self) -> dict:
        return (self.coordinator.data or {}).get(self.serial, {})

    @property
    def device(self) -> dict:
        return self._bundle.get("device", {})

    @property
    def real(self) -> dict:
        return self._bundle.get("real", {})

    @property
    def data_real(self) -> dict:
        return self._bundle.get("data_real", {})

    @property
    def settings(self) -> dict:
        return self._bundle.get("settings", {})

    @property
    def records(self) -> list[dict[str, Any]]:
        return records_mod.flatten(self._bundle.get("work"))

    def _get(self, key: str, default: Any = None) -> Any:
        """Feld aus dataRealInfo, realInfo oder Geräteliste (in dieser Reihenfolge)."""
        for source in (self.data_real, self.real, self.device):
            if key in source and source[key] is not None:
                return source[key]
        return default

    # --- Zustand --------------------------------------------------------------

    @property
    def name(self) -> str:
        return self.device.get("name") or "Katzenklo"

    @property
    def online(self) -> bool:
        return bool(self._get("online", False))

    @property
    def running_state(self) -> str | None:
        return self.real.get("runningState")

    @property
    def stopped(self) -> bool:
        return bool(self._get("deviceStoppedWorking", False))

    @property
    def message(self) -> str | None:
        text = self._get("exceptionMessage")
        return text.strip() if isinstance(text, str) and text.strip() else None

    @property
    def status(self) -> str:
        if not self.online:
            return "offline"
        if self.stopped:
            return "angehalten"
        state = str(self.running_state or "IDLE").upper()
        return "bereit" if state in ("IDLE", "STANDBY", "") else "arbeitet"

    @property
    def bin_full(self) -> bool:
        return bool(self._get("rubbishFullState", False))

    @property
    def bin_in_place(self) -> bool:
        return bool(self._get("rubbishInplaceState", True))

    @property
    def door_open(self) -> bool:
        return str(self._get("doorState", "CLOSE")).upper() == "OPEN"

    @property
    def problem(self) -> str | None:
        """Klartext des aktuellen Problems oder None."""
        if self.message:
            return self.message
        if self.bin_full:
            return "Abfalleimer voll"
        if not self.bin_in_place:
            return "Abfalleimer fehlt"
        if self.stopped:
            return "Gerät hat angehalten"
        if self._get("barnDoorError") or str(self._get("doorErrorState", "NORMAL")) != "NORMAL":
            return "Störung an der Tür"
        return None

    def days(self, key: str) -> int | None:
        value = self._get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    @property
    def litter_percent(self) -> int | None:
        value = self._get("weightPercent")
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    @property
    def deodorization_on(self) -> bool:
        if "deodorizationModeSwitch" in self.settings:
            return bool(self.settings["deodorizationModeSwitch"])
        return bool(self._get("deodorizationStateOn", False))

    @property
    def deodorization_mode(self) -> str:
        return str(
            self.settings.get("deodorizationMode") or self._get("actDeodorizationMode") or "SMART"
        )

    @property
    def auto_clean(self) -> bool | None:
        mode = self.settings.get("cleanMode")
        return None if mode is None else str(mode).upper() == "AUTO"

    @property
    def visits(self) -> list[dict[str, Any]]:
        return [describe_visit(r) for r in self.records if is_visit(r)]

    @property
    def visits_today(self) -> list[dict[str, Any]]:
        midnight = dt_util.start_of_local_day()
        return [v for v in self.visits if dt_util.parse_datetime(v["um"]) >= midnight]

    @property
    def last_visit(self) -> datetime | None:
        visits = self.visits
        return dt_util.parse_datetime(visits[0]["um"]) if visits else None

    @property
    def last_clean(self) -> datetime | None:
        for record in self.records:
            if is_clean(record):
                return records_mod.record_time(record)
        return None

    @property
    def timeline(self) -> list[dict[str, Any]]:
        """Letzte Einträge des Protokolls mit dem Text der App."""
        return [
            {
                "um": records_mod.record_time(r).isoformat(),
                "typ": r.get("eventType"),
                "text": r.get("content"),
                "art": "besuch"
                if is_visit(r)
                else "reinigung"
                if is_clean(r)
                else "luft"
                if is_air(r)
                else "sonst",
            }
            for r in self.records[:40]
        ]

    # --- Befehle --------------------------------------------------------------

    async def async_command(self, action: str) -> None:
        if action not in COMMANDS:
            raise HomeAssistantError(f"Unbekannter Befehl {action}")
        if action == "EMPTY" and (self.bin_full or not self.bin_in_place):
            raise HomeAssistantError(
                "Streu ausleeren abgelehnt: Der Abfallbehälter ist voll oder fehlt."
            )
        try:
            await self.api.exec_command(self.serial, action)
            self.last_error = None
        except PetlibroError as err:
            self.last_error = f"{COMMANDS[action]} fehlgeschlagen: {err}"
            _LOGGER.error("%s: %s", self.name, self.last_error)
            raise HomeAssistantError(self.last_error) from err
        finally:
            await self.coordinator.async_request_refresh()

    async def async_reset(self, what: str) -> None:
        """Wartungszähler zurücksetzen: "cleaning" oder "filter"."""
        try:
            if what == "cleaning":
                await self.api.cleaning_reset(self.serial)
            else:
                await self.api.filter_reset(self.serial)
        except PetlibroError as err:
            raise HomeAssistantError(f"Zurücksetzen fehlgeschlagen: {err}") from err
        self.coordinator.force_extra(self.serial)
        await self.coordinator.async_refresh()

    async def async_set_deodorization(self, on: bool) -> None:
        try:
            await self.api.set_deodorization(self.serial, self.deodorization_mode, on)
        except PetlibroError as err:
            raise HomeAssistantError(f"Geruchsneutralisierung: {err}") from err
        self.settings["deodorizationModeSwitch"] = on
        self.coordinator.async_update_listeners()
        self.coordinator.force_extra(self.serial)
        await self.coordinator.async_refresh()

    async def async_set_auto_clean(self, on: bool) -> None:
        delay = self.settings.get("autoDelaySec", 60)
        try:
            await self.api.set_clean_mode(self.serial, "AUTO" if on else "MANUAL", delay)
        except PetlibroError as err:
            raise HomeAssistantError(f"Reinigungsmodus: {err}") from err
        self.settings["cleanMode"] = "AUTO" if on else "MANUAL"
        self.coordinator.async_update_listeners()
        self.coordinator.force_extra(self.serial)
        await self.coordinator.async_refresh()

    # --- Ereignisse -------------------------------------------------------------

    @callback
    def handle_cloud_update(self) -> None:
        """Nach jedem Abruf: Probleme melden, neue Toilettengänge als Ereignis."""
        poll = self.coordinator.poll_count
        if poll == self._seen_poll or not self.coordinator.last_update_success:
            return
        first = self._seen_poll < 0
        self._seen_poll = poll
        problem = self.problem
        if problem != self._last_problem:
            notification_id = f"{DOMAIN}_{self.serial}_problem"
            if problem:
                persistent_notification.async_create(
                    self.hass,
                    f"**{self.name}**: {problem}",
                    title="Petlibro Pilot",
                    notification_id=notification_id,
                )
                self._fire("problem", message=problem)
            elif not first:
                persistent_notification.async_dismiss(self.hass, notification_id)
                self._fire("ok")
            self._last_problem = problem
        newest = next((r for r in self.records if is_visit(r)), None)
        if newest is not None:
            stamp = int(newest["recordTime"])
            if self._last_visit_ms is not None and stamp > self._last_visit_ms:
                self._fire("visit", **describe_visit(newest))
            self._last_visit_ms = stamp

    def _fire(self, action: str, **data: Any) -> None:
        self.hass.bus.async_fire(EVENT_LITTER, {"device_sn": self.serial, "action": action, **data})

