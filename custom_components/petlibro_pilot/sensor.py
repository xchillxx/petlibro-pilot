"""Sensoren: Status, aktuelle Kachel, nächste Fütterung, Schließzeit, Akku, WLAN."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import PetlibroConfigEntry
from .entity import LitterEntity, PetlibroEntity
from .litter import LITTER_STATUS
from .feeder import WetFeeder, describe_source
from .schedule import Schedule, next_feeding

STATUS_OPTIONS = ["geschlossen", "offen", "dreht", "oeffnet", "schliesst", "fehler"]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetlibroConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    entities: list[SensorEntity] = []
    for feeder in data.feeders.values():
        entities += [
            StatusSensor(feeder, "status"),
            PlatePositionSensor(feeder, "plate_position"),
            NextFeedingSensor(feeder, "next_feeding", data.schedules_for(feeder.serial)),
            CloseAtSensor(feeder, "close_at"),
            LastFeedingSensor(feeder, "last_feeding"),
            EatingTodaySensor(feeder, "eating_today"),
            *(TraySensor(feeder, f"tray_{p}_eaten", p) for p in (1, 2, 3)),
            BatterySensor(feeder, "battery"),
            WifiSensor(feeder, "wifi_rssi"),
        ]
    for litter in data.litters.values():
        entities += [
            LitterStatusSensor(litter, "litter_status"),
            LitterVisitsSensor(litter, "litter_visits_today"),
            LitterLastVisitSensor(litter, "litter_last_visit"),
            LitterLastCleanSensor(litter, "litter_last_clean"),
            LitterLevelSensor(litter, "litter_level"),
            LitterDaysSensor(litter, "litter_cleaning_days", "remainingCleaningDays", "mdi:spray-bottle"),
            LitterDaysSensor(litter, "litter_filter_days", "remainingReplacementDays", "mdi:air-filter"),
            LitterDaysSensor(litter, "litter_mat_days", "remainingMatDays", "mdi:rug"),
        ]
    async_add_entities(entities)


class StatusSensor(PetlibroEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUS_OPTIONS
    _attr_icon = "mdi:information-outline"

    @property
    def native_value(self) -> str:
        busy = self.feeder.busy
        if busy == "rotate":
            return "dreht"
        if busy == "open":
            return "oeffnet"
        if busy == "close":
            return "schliesst"
        if self.feeder.is_open:
            return "offen"
        if self.feeder.last_error:
            return "fehler"
        return "geschlossen"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        active = self.feeder.active or {}
        return {
            "kachel": active.get("plate"),
            "quelle": active.get("source"),
            "grund": self.feeder.open_reason,
            "von_aussen": bool(active.get("external")),
            "geoeffnet_um": active.get("opened_at"),
            "schliesst_um": active.get("close_at"),
            "letzter_fehler": self.feeder.last_error,
            "hinweis": self.feeder.close_note,
            "geraet_status": self.feeder.real.get("runningState"),
            "gefressen_s": self.feeder.active_eaten_seconds,
        }


class PlatePositionSensor(PetlibroEntity, SensorEntity):
    _attr_icon = "mdi:rotate-3d-variant"

    @property
    def native_value(self) -> int | None:
        return self.feeder.plate_position


class NextFeedingSensor(PetlibroEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, feeder: WetFeeder, key: str, schedules: list[Schedule]) -> None:
        super().__init__(feeder, key)
        self._schedules = schedules

    def _next(self) -> tuple[datetime, Schedule] | None:
        if not self.feeder.schedules_enabled:
            return None
        return next_feeding(
            self._schedules,
            dt_util.now(),
            lambda s: self.feeder.schedule_enabled.get(s.id, True),
        )

    @property
    def native_value(self) -> datetime | None:
        nxt = self._next()
        return nxt[0] if nxt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        nxt = self._next()
        return {
            "zeitplan": nxt[1].name if nxt else None,
            "kachel": nxt[1].plate if nxt else None,
            "dauer_min": nxt[1].duration if nxt else None,
            "alle_zeitplaene": [s.describe() for s in self._schedules],
        }


class CloseAtSensor(PetlibroEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:timer-sand"

    @property
    def native_value(self) -> datetime | None:
        return self.feeder.close_at


class LastFeedingSensor(PetlibroEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:history"

    @property
    def native_value(self) -> datetime | None:
        for item in self.feeder.history:
            if not item.get("error"):
                return dt_util.parse_datetime(item["opened_at"])
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "verlauf": [
                {**item, "grund": describe_source(item.get("source"))}
                for item in self.feeder.history[:10]
            ]
        }


class EatingTodaySensor(PetlibroEntity, SensorEntity):
    """Fresszeit heute laut Petlibro-Cloud (Minuten)."""

    _attr_icon = "mdi:cat"
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    @property
    def native_value(self) -> float | None:
        return self.feeder.eating_today_min

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "mahlzeiten_heute": self.feeder.eating_count_today,
            "besuche": self.feeder.eating_visits_today[:30],
        }


class BatterySensor(PetlibroEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> int | None:
        value = self.feeder.real.get("electricQuantity", self.feeder.device.get("electricQuantity"))
        return value if isinstance(value, (int, float)) else None


class WifiSensor(PetlibroEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    @property
    def native_value(self) -> int | None:
        value = self.feeder.real.get("wifiRssi")
        return value if isinstance(value, int) else None


class LitterStatusSensor(LitterEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = LITTER_STATUS
    _attr_icon = "mdi:cat"

    @property
    def native_value(self) -> str:
        return self.litter.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "meldung": self.litter.problem,
            "geraet_status": self.litter.running_state,
            "abfalleimer_voll": self.litter.bin_full,
            "tuer_offen": self.litter.door_open,
            "letzter_fehler": self.litter.last_error,
        }


class LitterVisitsSensor(LitterEntity, SensorEntity):
    """Toilettengänge heute (laut Protokoll der Cloud)."""

    _attr_icon = "mdi:paw"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    @property
    def native_value(self) -> int:
        return len(self.litter.visits_today)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"besuche": self.litter.visits_today[:20]}


class LitterLastVisitSensor(LitterEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:paw"

    @property
    def native_value(self) -> datetime | None:
        return self.litter.last_visit

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        visits = self.litter.visits
        return visits[0] if visits else {}


class LitterLastCleanSensor(LitterEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:broom"

    @property
    def native_value(self) -> datetime | None:
        return self.litter.last_clean


class LitterLevelSensor(LitterEntity, SensorEntity):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:grain"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        return self.litter.litter_percent


class LitterDaysSensor(LitterEntity, SensorEntity):
    _attr_native_unit_of_measurement = UnitOfTime.DAYS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, litter, key: str, field: str, icon: str) -> None:
        super().__init__(litter, key)
        self._field = field
        self._attr_icon = icon

    @property
    def native_value(self) -> int | None:
        return self.litter.days(self._field)


class TraySensor(PetlibroEntity, SensorEntity):
    """Fresszeit aus einer Schale seit dem letzten Befüllen (Minuten)."""

    _attr_icon = "mdi:bowl-mix"
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, feeder: WetFeeder, key: str, plate: int) -> None:
        super().__init__(feeder, key)
        self._plate = plate

    @property
    def native_value(self) -> float:
        return round(self.feeder.tray_eaten_seconds(self._plate) / 60, 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "sekunden": self.feeder.tray_eaten_seconds(self._plate),
            "befuellt_um": self.feeder.tray_refilled.get(self._plate),
        }
