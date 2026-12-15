"""Steuerung eines Wet Feeders: Kachel ansteuern, öffnen, nach Ablauf schließen."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import dt as dt_util

from . import records as records_mod
from .api import PetlibroApi, PetlibroError, PetlibroLidBlocked
from .const import (
    BLOCKED_MAX_RETRIES,
    BLOCKED_RETRY_DELAY,
    CLOSE_RETRIES,
    CLOSE_RETRY_BACKOFF_MIN,
    CLOSE_RETRY_DELAY_SECONDS,
    CLOUD_LOG_LENGTH,
    DEFAULT_DURATION_MIN,
    DOMAIN,
    EVENT_FEED,
    EXTERNAL_CLOSE_CONFIRM_POLLS,
    FEED_ID_TIMEOUT_SECONDS,
    HISTORY_LENGTH,
    MAX_DURATION_MIN,
    MIN_DURATION_MIN,
    NO_FEED_ID,
    PET_QUIET_SECONDS,
    PET_WAIT_MAX,
    PET_WAIT_STEP,
    PLATES,
    ROTATE_MAX_STEPS,
    ROTATE_POLL_SECONDS,
    ROTATE_TIMEOUT_SECONDS,
)

if TYPE_CHECKING:
    from .coordinator import PetlibroCoordinator

_LOGGER = logging.getLogger(__name__)


async def _pause(seconds: float) -> None:
    """Wartezeit (in Tests ersetzbar)."""
    await asyncio.sleep(seconds)


# Felder, unter denen die Cloud eine Fresszeit (Sekunden) melden kann.
EATING_TIME_KEYS = ("petEatingTime", "todayEatingTime", "eatingTime", "todayPetEatingTime")
EATING_COUNT_KEYS = ("todayEatingTimes", "eatingTimes", "todayEatingCount")


# Radar meldet einen Fressbesuch beim Weggehen – kurz nach dem Schließen noch mitzählen.
EATING_AFTER_CLOSE = timedelta(minutes=3)
# So lange darf das Protokoll nach einem Schließbefehl auf „zu“ warten lassen.
CLOSE_CONFIRM_AFTER = timedelta(minutes=3)
# Bei einem Fehler beim Öffnen: so oft im Protokoll nachsehen, ob doch geöffnet wurde.
OPEN_CONFIRM_TRIES = 4


def _source_for(event_type: str) -> str:
    return "petlibro_plan" if "PLAN" in event_type.upper() else "petlibro_app"


def describe_source(source: str | None) -> str | None:
    """Klartext, warum der Deckel offen ist bzw. war."""
    if not source:
        return None
    if source.startswith("zeitplan:"):
        return f"Zeitplan „{source.split(':', 1)[1]}“"
    if source.startswith("petlibro_plan"):
        detail = source.split(":", 1)[1] if ":" in source else ""
        return f"Plan in der Petlibro-App {detail}".strip()
    return {
        "petlibro_app": "Petlibro-App / Gerät",
        "auto_4h": "Gerät (nach 4 h automatisch)",
        "knopf": "Home Assistant",
        "karte": "Home Assistant",
        "manual": "Home Assistant",
        "dienst": "Automation/Dienst",
        "timer": "Zeit abgelaufen",
        "extern": "Petlibro-App oder Gerät",
        "restore": "nach HA-Neustart",
        "nicht_zu": "Schließen nicht bestätigt – Deckel noch offen",
        "nachschliessen": "erneutes Schließen",
        "neu_geoeffnet": "durch neues Öffnen ersetzt",
    }.get(source.split(":", 1)[0], source)


def is_valid_feed_id(value: Any) -> bool:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and value > 0
        and value != NO_FEED_ID
    )


def is_wet_feeder(device: dict) -> bool:
    """Polar Wet Food Feeder (PLAF109) und verwandte Nassfutter-Modelle erkennen."""
    name = str(device.get("productName") or "").lower()
    ident = str(device.get("productIdentifier") or "").upper()
    return ident.startswith("PLAF109") or "wet" in name or "polar" in name


class WetFeeder:
    """Ein Nassfutter-Automat mit drei Kacheln."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: PetlibroApi,
        coordinator: PetlibroCoordinator,
        serial: str,
        save_state: Callable[[], None],
    ) -> None:
        self.hass = hass
        self.api = api
        self.coordinator = coordinator
        self.serial = serial
        self._save_state = save_state
        self._lock = asyncio.Lock()
        self._close_unsub: CALLBACK_TYPE | None = None
        # Laufende Öffnung: plate, feed_id, opened_at, close_at (ISO), source
        self.active: dict[str, Any] | None = None
        self.schedules_enabled = True
        self.schedule_enabled: dict[str, bool] = {}
        self.manual_plate = 1
        self.manual_duration = DEFAULT_DURATION_MIN
        self.last_error: str | None = None
        self.busy: str | None = None  # "rotate" / "open" / "close" während einer Aktion
        # Verlauf der letzten Fütterungen (neueste zuerst)
        self.history: list[dict[str, Any]] = []
        # Änderungen der Cloud-Rohwerte (zum Nachvollziehen fremder Aktionen)
        self.cloud_log: list[dict[str, Any]] = []
        self._last_snapshot: dict[str, Any] | None = None
        self._seen_poll = -1
        self._cloud_missing = 0
        # Bereits beendete Fütterungen (IDs), damit Nachzügler der Cloud nicht neu zählen
        self._finished_ids: list[Any] = []
        # Bis hierhin sind Deckel-Ereignisse des Protokolls bereits verarbeitet
        self._handled_until: datetime | None = None
        # Nach einem Schließbefehl: auf „zu“ im Protokoll warten
        self._close_check_at: datetime | None = None
        self._close_retries = 0
        # Schließen nach Fehlern: Versuche bei blockiertem Deckel, fehlgeschlagene Runden
        self._blocked_tries = 0
        self._failed_rounds = 0
        # Seit wann das Schließen wartet, weil die Katze noch frisst
        self._pet_wait_since: datetime | None = None
        # Kurzer Hinweis für Karte/Status (z. B. „wartet, Katze frisst“)
        self.close_note: str | None = None
        self._close_task: asyncio.Task | None = None
        # Wann jede Schale zuletzt neu befüllt wurde (ISO, UTC); None = unbekannt
        self.tray_refilled: dict[int, str | None] = dict.fromkeys(PLATES)

    # --- Zustand aus der Cloud -------------------------------------------------

    @property
    def device(self) -> dict:
        return (self.coordinator.data or {}).get(self.serial, {}).get("device", {})

    @property
    def real(self) -> dict:
        return (self.coordinator.data or {}).get(self.serial, {}).get("real", {})

    @property
    def plan(self) -> dict:
        return (self.coordinator.data or {}).get(self.serial, {}).get("plan", {})

    @property
    def extra(self) -> dict:
        return (self.coordinator.data or {}).get(self.serial, {}).get("extra", {})

    @property
    def name(self) -> str:
        return self.device.get("name") or "Wet Feeder"

    @property
    def plate_position(self) -> int | None:
        pos = self.real.get("platePosition")
        return pos if pos in PLATES else None

    @property
    def is_open(self) -> bool:
        return self.active is not None

    @property
    def close_at(self) -> datetime | None:
        if not self.active or not self.active.get("close_at"):
            return None
        return dt_util.parse_datetime(self.active["close_at"])

    @property
    def open_reason(self) -> str | None:
        return describe_source((self.active or {}).get("source"))

    # --- Was die Cloud über den Deckel weiß ------------------------------------

    @property
    def cloud_feed_id(self) -> int | None:
        """ID einer laufenden manuellen Fütterung, falls die Cloud eine meldet."""
        feed_id = self.plan.get("manualFeedId")
        return feed_id if is_valid_feed_id(feed_id) else None

    @property
    def records(self) -> list[dict[str, Any]]:
        work = (self.coordinator.data or {}).get(self.serial, {}).get("work")
        return records_mod.flatten(work)

    @property
    def records_ok(self) -> bool:
        return self.coordinator.work_ok.get(self.serial, False)

    def eaten_seconds(self, start: datetime, end: datetime | None) -> int:
        return records_mod.eaten_between(
            records_mod.eating_visits(self.records),
            start,
            end + EATING_AFTER_CLOSE if end else None,
        )

    @property
    def eating_today_min(self) -> float | None:
        """Fresszeit heute in Minuten laut Petlibro (wie in der App)."""
        grain = self.extra.get("grain")
        if isinstance(grain, dict):
            for key in EATING_TIME_KEYS:
                value = grain.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    return round(value / 60, 1)
        visits = records_mod.eating_visits(self.records)
        if not visits:
            return None
        midnight = dt_util.start_of_local_day()
        return round(sum(s for at, s in visits if at >= midnight) / 60, 1)

    @property
    def eating_count_today(self) -> int | None:
        grain = self.extra.get("grain")
        if isinstance(grain, dict):
            for key in EATING_COUNT_KEYS:
                value = grain.get(key)
                if isinstance(value, int) and not isinstance(value, bool):
                    return value
        return None

    @property
    def eating_visits_today(self) -> list[dict[str, Any]]:
        midnight = dt_util.start_of_local_day()
        return [
            {"um": at.isoformat(), "sekunden": s}
            for at, s in records_mod.eating_visits(self.records)
            if at >= midnight
        ]

    @property
    def active_eaten_seconds(self) -> int | None:
        if not self.active or not self.active.get("opened_at"):
            return None
        opened = dt_util.parse_datetime(self.active["opened_at"])
        return self.eaten_seconds(opened, None) if opened else None

    @callback
    def handle_cloud_update(self) -> None:
        """Nach jedem Cloud-Abruf: Öffnen/Schließen von außen übernehmen."""
        poll = self.coordinator.poll_count
        if poll == self._seen_poll or not self.coordinator.last_update_success:
            return
        self._seen_poll = poll
        self._log_cloud()
        self._update_history_eaten()
        if self.busy or self._lock.locked():
            return
        door = records_mod.latest_door_event(self.records) if self.records_ok else None
        if self.active is None and self._close_check_at is not None and self.records_ok:
            if self._check_close_confirmed(door):
                return
        if self.active is None:
            if door and door.kind == records_mod.OPEN and self._is_new(door.at):
                self._adopt_external(
                    {"opened_at": door.at.isoformat(), "source": _source_for(door.event_type)}
                )
            elif not self.records_ok and self.cloud_feed_id is not None:
                if self.cloud_feed_id not in self._finished_ids:
                    self._adopt_external({"feed_id": self.cloud_feed_id, "source": "petlibro_app"})
            return
        opened = dt_util.parse_datetime(self.active.get("opened_at") or "")
        if door is not None:
            if door.kind == records_mod.CLOSED and opened and door.at > opened + timedelta(seconds=20):
                self._finish_external(door.at, "auto_4h" if door.auto else "extern")
            return
        if self.records_ok or not self.active.get("external"):
            return
        # Ohne Protokoll: externe Öffnung über die Feed-ID verfolgen
        if self.cloud_feed_id is not None:
            self._cloud_missing = 0
            return
        self._cloud_missing += 1
        if self._cloud_missing >= EXTERNAL_CLOSE_CONFIRM_POLLS:
            self._finish_external(dt_util.utcnow(), "extern")

    async def _confirm_opened(self, since: datetime) -> bool:
        """Steht im Protokoll ein Öffnen seit `since`? (mehrere Versuche)"""
        for attempt in range(OPEN_CONFIRM_TRIES):
            if attempt:
                await _pause(8)
            end = dt_util.utcnow()
            try:
                work = await self.api.work_records(
                    self.serial,
                    int((since - timedelta(minutes=10)).timestamp() * 1000),
                    int(end.timestamp() * 1000),
                )
            except PetlibroError:
                continue
            door = records_mod.latest_door_event(records_mod.flatten(work))
            if door and door.kind == records_mod.OPEN and door.at >= since - timedelta(seconds=30):
                return True
        return False

    def _check_close_confirmed(self, door: records_mod.DoorEvent | None) -> bool:
        """Nach dem Schließen: Bestätigung abwarten, sonst nachschließen bzw. melden.

        Gibt True zurück, wenn der weitere Abgleich in diesem Durchlauf entfallen soll.
        """
        assert self._close_check_at is not None
        now = dt_util.utcnow()
        if (
            door is None
            or door.kind == records_mod.CLOSED
            or door.at > self._close_check_at + timedelta(seconds=30)  # neue Öffnung danach
        ):
            self._close_check_at = None
            self._close_retries = 0
            return False
        if now - self._close_check_at < CLOSE_CONFIRM_AFTER:
            return True  # noch warten, nicht als neue Öffnung übernehmen
        if self._close_retries < 1:
            self._close_retries += 1
            self._close_check_at = None
            _LOGGER.warning("%s: Schließen nicht bestätigt, schließe erneut", self.name)
            self._start_close_task(self._retry_close())
            return True
        # Aufgeben: wieder als offen anzeigen und melden
        self._close_check_at = None
        self._close_retries = 0
        self._handled_until = None
        self._adopt_external({"opened_at": door.at.isoformat(), "source": "nicht_zu"})
        self._fail("Deckel ist laut Gerät nicht zugegangen – bitte erneut schließen", self.active["plate"], "close")
        return True

    async def _retry_close(self) -> None:
        try:
            await self.async_close(source="nachschliessen")
        except HomeAssistantError:
            pass  # bereits gemeldet

    def _is_new(self, at: datetime) -> bool:
        """Öffnung nach dem letzten von HA verarbeiteten Schließen?"""
        return self._handled_until is None or at > self._handled_until

    def _reset_close_trouble(self) -> None:
        """Nach erfolgreichem Schließen bzw. neuer Öffnung: Fehlerzähler zurücksetzen."""
        had_trouble = bool(self._blocked_tries or self._failed_rounds or self.close_note)
        self._blocked_tries = 0
        self._failed_rounds = 0
        self._pet_wait_since = None
        self.close_note = None
        if had_trouble:
            persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_{self.serial}_error")

    def _adopt_external(self, info: dict[str, Any]) -> None:
        self.active = {
            "plate": self.plate_position,
            "feed_id": info.get("feed_id"),
            "opened_at": info.get("opened_at") or dt_util.utcnow().isoformat(),
            "close_at": None,
            "duration": None,
            "source": info["source"],
            "external": True,
        }
        self._cloud_missing = 0
        self.last_error = None
        _LOGGER.info("%s: offen laut Cloud (%s)", self.name, describe_source(info["source"]))
        self._save_state()
        self._fire("opened", self.active["plate"], info["source"])

    def _remember_finished(self, feed_id: Any) -> None:
        if feed_id is not None and feed_id != NO_FEED_ID:
            self._finished_ids = [feed_id, *self._finished_ids][:10]

    def _finish_external(self, closed: datetime, closed_by: str) -> None:
        self._cancel_close_timer()
        finished = self.active or {}
        self._remember_finished(finished.get("feed_id"))
        self._handled_until = max(closed, dt_util.utcnow())
        self.active = None
        self._cloud_missing = 0
        self.last_error = None
        self._reset_close_trouble()
        opened = dt_util.parse_datetime(finished.get("opened_at") or "")
        self._add_history(
            {
                "opened_at": finished.get("opened_at"),
                "closed_at": closed.isoformat(),
                "plate": finished.get("plate"),
                "plates": finished.get("plates"),
                "plate_changes": finished.get("plate_changes"),
                "planned": finished.get("duration"),
                "minutes": round((closed - opened).total_seconds() / 60, 1) if opened else None,
                "source": finished.get("source"),
                "closed_by": closed_by,
                "eaten_s": self.eaten_seconds(opened, closed) if opened else None,
            }
        )
        _LOGGER.info("%s: außerhalb von HA geschlossen (%s)", self.name, closed_by)
        self._save_state()
        self._fire("closed", finished.get("plate"), closed_by)

    def _update_history_eaten(self) -> None:
        """Fresszeit je Mahlzeit (und je Schale) nachtragen, solange das Protokoll reicht."""
        records = self.records
        if not records:
            return
        oldest = records_mod.record_time(records[-1])
        visits = records_mod.eating_visits(records)
        changed = False
        for item in self.history:
            opened = dt_util.parse_datetime(item.get("opened_at") or "")
            closed = dt_util.parse_datetime(item.get("closed_at") or "")
            if item.get("error") or not opened or not closed or opened < oldest:
                continue
            eaten = records_mod.eaten_between(visits, opened, closed + EATING_AFTER_CLOSE)
            by_plate = _eaten_by_plate(item, visits, closed + EATING_AFTER_CLOSE)
            if item.get("eaten_s") != eaten or item.get("eaten_by_plate") != by_plate:
                item["eaten_s"] = eaten
                item["eaten_by_plate"] = by_plate
                changed = True
        if changed:
            self._save_state()

    # --- Fresszeit je Schale seit dem Befüllen -----------------------------------

    def tray_eaten_seconds(self, plate: int) -> int:
        """Sekunden, die aus dieser Schale seit dem letzten Befüllen gefressen wurden."""
        # Nie als befüllt markiert: ab heute 0 Uhr zählen.
        since = dt_util.parse_datetime(self.tray_refilled.get(plate) or "") or dt_util.start_of_local_day()
        items = list(self.history)
        if self.active and self.active.get("opened_at"):
            visits = records_mod.eating_visits(self.records)
            items.insert(0, {**self.active, "eaten_by_plate": _eaten_by_plate(self.active, visits, None)})
        total = 0
        for item in items:
            if item.get("error"):
                continue
            opened = dt_util.parse_datetime(item.get("opened_at") or "")
            if not opened or (since and opened < since):
                continue
            by_plate = item.get("eaten_by_plate")
            if by_plate is None and item.get("eaten_s") and item.get("plate") in PLATES:
                by_plate = {str(item["plate"]): item["eaten_s"]}
            total += int((by_plate or {}).get(str(plate), 0))
        return total

    def mark_refilled(self, plate: int | None) -> None:
        """Schale(n) als neu befüllt merken; die Fresszeit dieser Schale beginnt bei 0."""
        now = dt_util.utcnow().isoformat()
        for p in PLATES if plate is None else (plate,):
            self.tray_refilled[p] = now
        self._fire("refilled", plate, "knopf")
        self.save()

    def _log_cloud(self) -> None:
        real, plan, extra = self.real, self.plan, self.extra
        snapshot: dict[str, Any] = {
            "running": real.get("runningState"),
            "pos": real.get("platePosition"),
            "feed_id": plan.get("manualFeedId"),
            "door_error": real.get("doorErrorState"),
            "barn_error": real.get("barnDoorError"),
            "plan": [
                [
                    e.get("id"),
                    e.get("executionStartTime"),
                    e.get("state"),
                    e.get("realExecutionTime"),
                    e.get("realFeedDuration"),
                    e.get("failReason"),
                ]
                for e in (plan.get("plan") or [])
                if isinstance(e, dict)
            ],
        }
        grain = extra.get("grain")
        if isinstance(grain, dict):
            snapshot["grain"] = {
                k: v for k, v in grain.items() if isinstance(v, (int, float, str, bool)) or v is None
            }
        if snapshot == self._last_snapshot:
            return
        self._last_snapshot = snapshot
        self.cloud_log = [{"at": dt_util.utcnow().isoformat(), **snapshot}, *self.cloud_log][
            :CLOUD_LOG_LENGTH
        ]
        self._save_state()

    # --- Persistenz ------------------------------------------------------------

    def export_state(self) -> dict:
        return {
            "active": self.active,
            "schedules_enabled": self.schedules_enabled,
            "schedule_enabled": self.schedule_enabled,
            "manual_plate": self.manual_plate,
            "manual_duration": self.manual_duration,
            "history": self.history,
            "cloud_log": self.cloud_log,
            "tray_refilled": {str(p): v for p, v in self.tray_refilled.items()},
        }

    async def async_restore(self, saved: dict | None) -> None:
        """Nach HA-Start: offene Kachel weiter überwachen oder überfällig schließen."""
        saved = saved or {}
        self.schedules_enabled = bool(saved.get("schedules_enabled", True))
        self.schedule_enabled = dict(saved.get("schedule_enabled") or {})
        if saved.get("manual_plate") in PLATES:
            self.manual_plate = saved["manual_plate"]
        if isinstance(saved.get("manual_duration"), int):
            self.manual_duration = saved["manual_duration"]
        if isinstance(saved.get("history"), list):
            self.history = saved["history"][:HISTORY_LENGTH]
        if isinstance(saved.get("cloud_log"), list):
            self.cloud_log = saved["cloud_log"][:CLOUD_LOG_LENGTH]
        for key, value in (saved.get("tray_refilled") or {}).items():
            if key.isdigit() and int(key) in PLATES and isinstance(value, str):
                self.tray_refilled[int(key)] = value
        active = saved.get("active")
        if not active:
            return
        self.active = active
        if active.get("external"):
            return  # gehört der Petlibro-App; der nächste Abruf klärt den Stand
        close_at = self.close_at
        if close_at is None or close_at <= dt_util.utcnow():
            _LOGGER.info("%s: Öffnung war beim Neustart überfällig, schließe jetzt", self.name)
            self._start_close_task(self._auto_close("restore"))
        else:
            self._arm_close_timer(close_at)

    # --- Aktionen --------------------------------------------------------------

    async def async_open(self, plate: int, duration_min: int, source: str = "manual") -> None:
        """Kachel ansteuern, öffnen und nach `duration_min` Minuten wieder schließen."""
        if plate not in PLATES:
            raise HomeAssistantError(f"Kachel {plate} gibt es nicht (1–3)")
        duration_min = max(MIN_DURATION_MIN, min(MAX_DURATION_MIN, int(duration_min)))
        async with self._lock:
            try:
                if self.active:
                    await self._end_before_open(source)
                self.busy = "rotate"
                self._notify()
                await self._rotate_to_locked(plate)
                self.busy = "open"
                self._notify()
                started = dt_util.utcnow()
                try:
                    result = await self.api.manual_feed_now(self.serial, plate)
                except PetlibroError as err:
                    # Die Cloud antwortet manchmal zu spät, das Gerät öffnet trotzdem.
                    if not await self._confirm_opened(started):
                        raise
                    _LOGGER.warning("%s: Öffnen meldete %s, Gerät hat aber geöffnet", self.name, err)
                    result = None
                self._close_check_at = None
                self._close_retries = 0
                self._reset_close_trouble()
                feed_id = await self._find_feed_id(result)
                now = dt_util.utcnow()
                close_at = now + timedelta(minutes=duration_min)
                self.active = {
                    "plate": plate,
                    "feed_id": feed_id,
                    "opened_at": now.isoformat(),
                    "close_at": close_at.isoformat(),
                    "duration": duration_min,
                    "source": source,
                }
                self.last_error = None
                self._arm_close_timer(close_at)
                self._save_state()
                self._fire("opened", plate, source)
                _LOGGER.info(
                    "%s: Kachel %s offen für %s min (%s, feedId %s)",
                    self.name, plate, duration_min, source, feed_id,
                )
            except (PetlibroError, HomeAssistantError) as err:
                self._fail(f"Öffnen Kachel {plate} fehlgeschlagen: {err}", plate, source)
                self._add_history(
                    {
                        "opened_at": dt_util.utcnow().isoformat(),
                        "plate": plate,
                        "source": source,
                        "error": str(err),
                    }
                )
                raise HomeAssistantError(str(err)) from err
            finally:
                self.busy = None
                await self.coordinator.async_request_refresh()
                self._notify()

    async def _end_before_open(self, source: str) -> None:
        """Vor einer neuen Öffnung die laufende beenden – notfalls ohne Schließbefehl.

        15.12.2026: Nach einer Blockade (2043) nahm das Gerät stundenlang kein
        `stopFeedNow` an, HA zeigte „offen“, obwohl der Deckel zu war. Erst Öffnen in
        der Petlibro-App (`manualFeedNow`) löste das Gerät. Darum: Hängt das Schließen
        schon, gar nicht erst versuchen; scheitert es jetzt, trotzdem öffnen.
        """
        if self._failed_rounds or self._blocked_tries:
            _LOGGER.warning(
                "%s: Schließen hängt – öffne ohne vorheriges Schließen (löst das Gerät)", self.name
            )
            self._finish_external(dt_util.utcnow(), "neu_geoeffnet")
            return
        try:
            await self._close_locked(source=f"{source}:vor_neuer_oeffnung")
        except HomeAssistantError:
            _LOGGER.warning("%s: Schließen vor dem Öffnen fehlgeschlagen, öffne trotzdem", self.name)
            self._finish_external(dt_util.utcnow(), "neu_geoeffnet")
            return
        await _pause(3)

    async def async_feed_audio(self) -> None:
        """Lockton am Gerät abspielen."""
        await self.api.feed_audio(self.serial)

    async def async_close(self, source: str = "manual") -> None:
        async with self._lock:
            try:
                await self._close_locked(source)
            finally:
                await self.coordinator.async_request_refresh()
                self._notify()

    async def async_rotate_to(self, plate: int) -> None:
        if plate not in PLATES:
            raise HomeAssistantError(f"Kachel {plate} gibt es nicht (1–3)")
        async with self._lock:
            # Auch bei offenem Deckel erlaubt: dann kommt die nächste Kachel unter die
            # Öffnung, die Fütterung läuft weiter (wie „Teller drehen“ in der App).
            self.busy = "rotate"
            self._notify()
            try:
                await self._rotate_to_locked(plate)
                self._track_open_plate()
            except (PetlibroError, HomeAssistantError) as err:
                self._fail(f"Drehen auf Kachel {plate} fehlgeschlagen: {err}", plate, "rotate")
                raise HomeAssistantError(str(err)) from err
            finally:
                self.busy = None
                await self.coordinator.async_request_refresh()
                self._notify()

    async def async_rotate_one(self) -> None:
        async with self._lock:
            self.busy = "rotate"
            self._notify()
            try:
                before = await self._read_position()
                await self.api.rotate_one(self.serial)
                deadline = time.monotonic() + ROTATE_TIMEOUT_SECONDS
                while True:
                    await _pause(ROTATE_POLL_SECONDS)
                    position = await self._read_position()
                    if position != before or time.monotonic() >= deadline:
                        break
                self._track_open_plate()
            except PetlibroError as err:
                raise HomeAssistantError(f"Drehen fehlgeschlagen: {err}") from err
            finally:
                self.busy = None
                await self.coordinator.async_request_refresh()
                self._notify()

    def _track_open_plate(self) -> None:
        """Bei offenem Deckel: die jetzt vorne stehende Kachel als offene merken."""
        if not self.active or self.plate_position is None:
            return
        if self.active.get("plate") == self.plate_position:
            return
        plates = list(self.active.get("plates") or [self.active.get("plate")])
        plates.append(self.plate_position)
        self.active["plates"] = [p for p in plates if p in PLATES]
        changes = list(self.active.get("plate_changes") or [])
        changes.append([dt_util.utcnow().isoformat(), self.plate_position])
        self.active["plate_changes"] = changes
        self.active["plate"] = self.plate_position
        self._save_state()
        self._fire("rotated", self.plate_position, self.active.get("source") or "")

    # --- intern ----------------------------------------------------------------

    async def _read_position(self) -> int | None:
        real = await self.api.real_info(self.serial)
        self.coordinator.update_real(self.serial, real)
        pos = real.get("platePosition")
        return pos if pos in PLATES else None

    async def _rotate_to_locked(self, plate: int) -> None:
        """Dreht schrittweise, bis die Cloud die Zielkachel meldet.

        Die Drehrichtung wird nicht angenommen, sondern nach jedem Schritt gelesen.
        """
        position = await self._read_position()
        steps = 0
        while position != plate:
            if steps >= ROTATE_MAX_STEPS:
                raise HomeAssistantError(
                    f"Kachel {plate} nach {steps} Drehungen nicht erreicht (steht auf {position})"
                )
            before = position
            await self.api.rotate_one(self.serial)
            steps += 1
            deadline = time.monotonic() + ROTATE_TIMEOUT_SECONDS
            while True:
                await _pause(ROTATE_POLL_SECONDS)
                position = await self._read_position()
                if position != before or time.monotonic() >= deadline:
                    break
            _LOGGER.debug("%s: Drehung %s → Kachel %s", self.name, steps, position)

    async def _find_feed_id(self, open_result: Any) -> int | None:
        """Die Feed-ID braucht man zum Schließen; die Cloud liefert sie über den Plan."""
        if isinstance(open_result, int) and not isinstance(open_result, bool):
            return open_result
        if isinstance(open_result, dict):
            for key in ("feedId", "manualFeedId", "id"):
                if isinstance(open_result.get(key), int):
                    return open_result[key]
        deadline = time.monotonic() + FEED_ID_TIMEOUT_SECONDS
        while True:
            plan = await self.api.wet_plan(self.serial)
            self.coordinator.update_plan(self.serial, plan)
            feed_id = plan.get("manualFeedId")
            if is_valid_feed_id(feed_id):
                return feed_id
            if time.monotonic() >= deadline:
                # Ohne echte ID schließt stopFeedNow auch mit dem Platzhalter.
                _LOGGER.info("%s: keine eigene Feed-ID gemeldet (%s)", self.name, feed_id)
                return feed_id if isinstance(feed_id, int) else None
            await _pause(2)

    async def _close_locked(self, source: str) -> None:
        self._cancel_close_timer()
        plate = (self.active or {}).get("plate")
        feed_id = (self.active or {}).get("feed_id")
        self.busy = "close"
        self._notify()
        last_err: Exception | None = None
        closed = False
        blocked = False
        try:
            for attempt in range(CLOSE_RETRIES):
                try:
                    if not isinstance(feed_id, int):
                        plan = await self.api.wet_plan(self.serial)
                        self.coordinator.update_plan(self.serial, plan)
                        feed_id = plan.get("manualFeedId")
                    if not isinstance(feed_id, int):
                        # Die Cloud meldet keine ID (None oder Platzhalter): mit dem
                        # Platzhalter schließt stopFeedNow trotzdem (02.–11.12.2026 erprobt).
                        feed_id = NO_FEED_ID
                    await self.api.stop_feed_now(self.serial, feed_id)
                    self._close_check_at = dt_util.utcnow()
                    closed = True
                    break
                except PetlibroLidBlocked as err:
                    # Katze im Weg: sofortiges Nachschieben hilft nicht und hat das
                    # Gerät am 15.12.2026 stundenlang hängen lassen → in 1 min erneut.
                    last_err = err
                    blocked = True
                    _LOGGER.warning("%s: Deckel blockiert beim Schließen: %s", self.name, err)
                    break
                except PetlibroError as err:
                    last_err = err
                    _LOGGER.warning(
                        "%s: Schließen Versuch %s fehlgeschlagen: %s", self.name, attempt + 1, err
                    )
                    feed_id = None  # beim nächsten Versuch neu holen
                    if attempt < CLOSE_RETRIES - 1:
                        await _pause(CLOSE_RETRY_DELAY_SECONDS)
            if not closed:
                self._close_failed(blocked, last_err, plate, source)
        finally:
            self.busy = None
        finished = self.active or {}
        self._remember_finished(finished.get("feed_id"))
        self.active = None
        self.last_error = None
        self._reset_close_trouble()
        self._cloud_missing = 0
        self._handled_until = dt_util.utcnow()
        if finished.get("opened_at"):
            opened = dt_util.parse_datetime(finished["opened_at"])
            closed = dt_util.utcnow()
            self._add_history(
                {
                    "opened_at": finished["opened_at"],
                    "closed_at": closed.isoformat(),
                    "plate": plate,
                    "plates": finished.get("plates"),
                    "plate_changes": finished.get("plate_changes"),
                    "planned": finished.get("duration"),
                    "minutes": round((closed - opened).total_seconds() / 60, 1) if opened else None,
                    "source": finished.get("source"),
                    "closed_by": source,
                }
            )
        self._save_state()
        self._fire("closed", plate, source)
        _LOGGER.info("%s: geschlossen (%s)", self.name, source)

    def _close_failed(
        self, blocked: bool, err: Exception | None, plate: int | None, source: str
    ) -> None:
        """Schließen hat nicht geklappt: nächsten Versuch planen, melden, Fehler werfen."""
        now = dt_util.utcnow()
        if blocked and self._blocked_tries < BLOCKED_MAX_RETRIES:
            self._blocked_tries += 1
            self._arm_close_timer(now + BLOCKED_RETRY_DELAY)
            message = "Deckel blockiert – frisst die Katze noch? Neuer Versuch in 1 min"
            self.last_error = message
            self.close_note = message
            self._fire("blocked", plate, source)
            raise HomeAssistantError(message)
        self._failed_rounds += 1
        delay = CLOSE_RETRY_BACKOFF_MIN[min(self._failed_rounds, len(CLOSE_RETRY_BACKOFF_MIN)) - 1]
        self._arm_close_timer(now + timedelta(minutes=delay))
        if blocked:
            hint = " Der Deckel bleibt blockiert – bitte am Gerät nachsehen."
        elif self._failed_rounds >= 2:
            hint = (
                " Das Gerät reagiert nicht auf Befehle – bitte nachsehen; hilft das nicht,"
                " Strom (auch Batterien) 5 min trennen."
            )
        else:
            hint = ""
        self.close_note = None
        self._fail(f"Schließen fehlgeschlagen: {err}.{hint} Neuer Versuch in {delay} min", plate, source)
        raise HomeAssistantError(f"Schließen fehlgeschlagen: {err}")

    async def _pet_is_eating(self) -> bool:
        """Frisst die Katze gerade? (letzter Radar-Besuch erst vor Kurzem zu Ende)"""
        now = dt_util.utcnow()
        try:
            work = await self.api.work_records(
                self.serial,
                int((now - timedelta(minutes=10)).timestamp() * 1000),
                int(now.timestamp() * 1000),
            )
        except PetlibroError:
            return False  # ohne Protokoll nicht blockieren
        visits = records_mod.eating_visits(records_mod.flatten(work))
        return bool(visits) and (now - visits[0][0]).total_seconds() < PET_QUIET_SECONDS

    async def _wait_for_pet(self) -> bool:
        """Vor dem automatischen Schließen: warten, solange die Katze frisst (max. 10 min).

        Am 13. und 15.12.2026 schloss der Timer genau beim Fressen, das Gerät meldete
        2043 (Deckel blockiert). Gibt True zurück, wenn das Schließen verschoben wurde.
        """
        if not self.active or self._lock.locked():
            return False
        now = dt_util.utcnow()
        if self._pet_wait_since and now - self._pet_wait_since >= PET_WAIT_MAX:
            return False
        if not await self._pet_is_eating():
            return False
        if self._pet_wait_since is None:
            self._pet_wait_since = now
            _LOGGER.info("%s: Katze frisst gerade, Schließen wartet", self.name)
        if not self.active:
            return False
        close_at = now + PET_WAIT_STEP
        self.active["close_at"] = close_at.isoformat()
        self.close_note = "Katze frisst gerade – Schließen wartet kurz"
        self._arm_close_timer(close_at)
        self._save_state()
        self._notify()
        return True

    def _start_close_task(self, coro: Any) -> None:
        """Schließ-Aufgabe starten und merken (beim HA-Stopp abbrechen)."""
        task = self.hass.async_create_task(coro)
        self._close_task = task
        task.add_done_callback(
            lambda t: setattr(self, "_close_task", None) if self._close_task is t else None
        )

    def _arm_close_timer(self, close_at: datetime) -> None:
        self._cancel_close_timer()

        @callback
        def _due(_now: datetime) -> None:
            self._close_unsub = None
            self._start_close_task(self._auto_close())

        self._close_unsub = async_track_point_in_utc_time(self.hass, _due, close_at)

    async def _auto_close(self, source: str = "timer") -> None:
        if await self._wait_for_pet():
            return
        try:
            await self.async_close(source=source)
        except HomeAssistantError:
            pass  # bereits gemeldet

    def _cancel_close_timer(self) -> None:
        if self._close_unsub:
            self._close_unsub()
            self._close_unsub = None

    def _add_history(self, item: dict[str, Any]) -> None:
        self.history = [item, *self.history][:HISTORY_LENGTH]

    def save(self) -> None:
        self._save_state()
        self._notify()

    def shutdown(self) -> None:
        self._cancel_close_timer()
        if self._close_task and not self._close_task.done():
            self._close_task.cancel()

    def _fire(self, action: str, plate: int | None, source: str) -> None:
        self.hass.bus.async_fire(
            EVENT_FEED,
            {"device_sn": self.serial, "action": action, "plate": plate, "source": source},
        )

    def _fail(self, message: str, plate: int | None, source: str) -> None:
        self.last_error = message
        _LOGGER.error("%s: %s", self.name, message)
        self._fire("failed", plate, source)
        persistent_notification.async_create(
            self.hass,
            f"**{self.name}**: {message}",
            title="Petlibro Pilot",
            notification_id=f"{DOMAIN}_{self.serial}_error",
        )

    def _notify(self) -> None:
        self.coordinator.async_update_listeners()



def _eaten_by_plate(
    item: dict[str, Any], visits: list[tuple[datetime, int]], end: datetime | None
) -> dict[str, int]:
    """Fressbesuche einer Öffnung den Schalen zuordnen (Drehen bei offenem Deckel)."""
    opened = dt_util.parse_datetime(item.get("opened_at") or "")
    if not opened:
        return {}
    plates = item.get("plates") or [item.get("plate")]
    timeline: list[tuple[datetime, Any]] = [(opened, plates[0])]
    for stamp, plate in item.get("plate_changes") or []:
        at = dt_util.parse_datetime(stamp)
        if at:
            timeline.append((at, plate))
    result: dict[str, int] = {}
    for at, seconds in visits:
        if at < opened or (end is not None and at > end):
            continue
        plate = timeline[0][1]
        for change_at, change_plate in timeline:
            if change_at <= at:
                plate = change_plate
        if plate in PLATES:
            result[str(plate)] = result.get(str(plate), 0) + seconds
    return result
