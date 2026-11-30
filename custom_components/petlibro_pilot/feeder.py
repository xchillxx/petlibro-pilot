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

from .api import PetlibroApi, PetlibroError
from .const import (
    CLOSE_RETRIES,
    CLOSE_RETRY_DELAY_SECONDS,
    DEFAULT_DURATION_MIN,
    DOMAIN,
    HISTORY_LENGTH,
    EVENT_FEED,
    FEED_ID_TIMEOUT_SECONDS,
    MAX_DURATION_MIN,
    MIN_DURATION_MIN,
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
        if not self.active:
            return None
        return dt_util.parse_datetime(self.active["close_at"])

    # --- Persistenz ------------------------------------------------------------

    def export_state(self) -> dict:
        return {
            "active": self.active,
            "schedules_enabled": self.schedules_enabled,
            "schedule_enabled": self.schedule_enabled,
            "manual_plate": self.manual_plate,
            "manual_duration": self.manual_duration,
            "history": self.history,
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
        active = saved.get("active")
        if not active:
            return
        self.active = active
        close_at = self.close_at
        if close_at is None or close_at <= dt_util.utcnow():
            _LOGGER.info("%s: Öffnung war beim Neustart überfällig, schließe jetzt", self.name)
            self.hass.async_create_task(self.async_close(source="restore"))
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
                    await self._close_locked(source=f"{source}:vor_neuer_oeffnung")
                    await _pause(3)
                self.busy = "rotate"
                self._notify()
                await self._rotate_to_locked(plate)
                self.busy = "open"
                self._notify()
                result = await self.api.manual_feed_now(self.serial, plate)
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
            if self.active:
                raise HomeAssistantError("Deckel ist offen – erst schließen, dann drehen")
            self.busy = "rotate"
            self._notify()
            try:
                await self._rotate_to_locked(plate)
            except (PetlibroError, HomeAssistantError) as err:
                self._fail(f"Drehen auf Kachel {plate} fehlgeschlagen: {err}", plate, "rotate")
                raise HomeAssistantError(str(err)) from err
            finally:
                self.busy = None
                await self.coordinator.async_request_refresh()
                self._notify()

    async def async_rotate_one(self) -> None:
        async with self._lock:
            if self.active:
                raise HomeAssistantError("Deckel ist offen – erst schließen, dann drehen")
            await self.api.rotate_one(self.serial)
            await _pause(ROTATE_POLL_SECONDS)
            await self.coordinator.async_request_refresh()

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
            if isinstance(feed_id, int):
                return feed_id
            if time.monotonic() >= deadline:
                _LOGGER.warning("%s: keine Feed-ID nach dem Öffnen gefunden", self.name)
                return None
            await _pause(2)

    async def _close_locked(self, source: str) -> None:
        self._cancel_close_timer()
        plate = (self.active or {}).get("plate")
        feed_id = (self.active or {}).get("feed_id")
        self.busy = "close"
        self._notify()
        last_err: Exception | None = None
        try:
            for attempt in range(CLOSE_RETRIES):
                try:
                    if not isinstance(feed_id, int):
                        plan = await self.api.wet_plan(self.serial)
                        self.coordinator.update_plan(self.serial, plan)
                        feed_id = plan.get("manualFeedId")
                    if not isinstance(feed_id, int):
                        # Nichts offen laut Cloud (z. B. am Gerät geschlossen).
                        _LOGGER.info("%s: keine offene Fütterung gemeldet", self.name)
                        break
                    await self.api.stop_feed_now(self.serial, feed_id)
                    break
                except PetlibroError as err:
                    last_err = err
                    _LOGGER.warning(
                        "%s: Schließen Versuch %s fehlgeschlagen: %s", self.name, attempt + 1, err
                    )
                    feed_id = None  # beim nächsten Versuch neu holen
                    if attempt < CLOSE_RETRIES - 1:
                        await _pause(CLOSE_RETRY_DELAY_SECONDS)
            else:
                # Deckel bleibt offen: in 5 Minuten erneut versuchen.
                self._arm_close_timer(dt_util.utcnow() + timedelta(minutes=5))
                self._fail(f"Schließen fehlgeschlagen: {last_err}", plate, source)
                raise HomeAssistantError(f"Schließen fehlgeschlagen: {last_err}")
        finally:
            self.busy = None
        finished = self.active or {}
        self.active = None
        self.last_error = None
        if finished.get("opened_at"):
            opened = dt_util.parse_datetime(finished["opened_at"])
            closed = dt_util.utcnow()
            self._add_history(
                {
                    "opened_at": finished["opened_at"],
                    "closed_at": closed.isoformat(),
                    "plate": plate,
                    "planned": finished.get("duration"),
                    "minutes": round((closed - opened).total_seconds() / 60, 1) if opened else None,
                    "source": finished.get("source"),
                    "closed_by": source,
                }
            )
        self._save_state()
        self._fire("closed", plate, source)
        _LOGGER.info("%s: geschlossen (%s)", self.name, source)

    def _arm_close_timer(self, close_at: datetime) -> None:
        self._cancel_close_timer()

        @callback
        def _due(_now: datetime) -> None:
            self._close_unsub = None
            self.hass.async_create_task(self._auto_close())

        self._close_unsub = async_track_point_in_utc_time(self.hass, _due, close_at)

    async def _auto_close(self) -> None:
        try:
            await self.async_close(source="timer")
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
