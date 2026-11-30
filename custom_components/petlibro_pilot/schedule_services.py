"""Dienste zum Anlegen, Ändern und Löschen von Zeitplänen (für Karte und Automationen)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
import uuid

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr

from .const import (
    CONF_SCHEDULES,
    DOMAIN,
    MAX_DURATION_MIN,
    MIN_DURATION_MIN,
    PLATES,
    SERVICE_ADD_SCHEDULE,
    SERVICE_DELETE_SCHEDULE,
    SERVICE_UPDATE_SCHEDULE,
    WEEKDAYS,
)
from .schedule import Schedule, parse_time

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .feeder import WetFeeder


def _time(value: Any) -> str:
    try:
        return parse_time(str(value)).strftime("%H:%M")
    except (ValueError, TypeError) as err:
        raise vol.Invalid(f"Uhrzeit {value!r} ungültig") from err


FIELDS = {
    vol.Optional("name"): vol.All(cv.string, vol.Length(min=1, max=40)),
    vol.Optional("weekdays"): vol.All(cv.ensure_list, [vol.In(WEEKDAYS)], vol.Length(min=1)),
    vol.Optional("time"): _time,
    vol.Optional("plate"): vol.All(vol.Coerce(int), vol.In(PLATES)),
    vol.Optional("duration"): vol.All(
        vol.Coerce(int), vol.Range(min=MIN_DURATION_MIN, max=MAX_DURATION_MIN)
    ),
    vol.Optional("enabled"): cv.boolean,
}

ADD_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): cv.string,
        vol.Required("name"): FIELDS[vol.Optional("name")],
        vol.Required("weekdays"): FIELDS[vol.Optional("weekdays")],
        vol.Required("time"): _time,
        vol.Required("plate"): FIELDS[vol.Optional("plate")],
        vol.Required("duration"): FIELDS[vol.Optional("duration")],
        vol.Optional("enabled"): cv.boolean,
    }
)
UPDATE_SCHEMA = vol.Schema({vol.Required("schedule_id"): cv.string, **FIELDS})
DELETE_SCHEMA = vol.Schema({vol.Required("schedule_id"): cv.string})


def _entry_and_feeder(hass: HomeAssistant, device_id: str) -> tuple[ConfigEntry, WetFeeder]:
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        raise ServiceValidationError(f"Gerät {device_id} unbekannt")
    serials = {ident[1] for ident in device.identifiers if ident[0] == DOMAIN}
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        for serial in serials:
            if serial in entry.runtime_data.feeders:
                return entry, entry.runtime_data.feeders[serial]
    raise ServiceValidationError("Das Gerät ist kein Petlibro-Pilot-Wet-Feeder")


def _find_schedule(hass: HomeAssistant, schedule_id: str) -> tuple[ConfigEntry, dict]:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        for raw in entry.options.get(CONF_SCHEDULES, []):
            if raw.get("id") == schedule_id:
                return entry, raw
    raise ServiceValidationError(f"Zeitplan {schedule_id} nicht gefunden")


def _store_enabled(entry: ConfigEntry, device_sn: str, schedule_id: str, enabled: bool | None) -> None:
    feeder = entry.runtime_data.feeders.get(device_sn)
    if feeder is None or enabled is None:
        return
    feeder.schedule_enabled[schedule_id] = enabled
    feeder.save()


def _write(hass: HomeAssistant, entry: ConfigEntry, schedules: list[dict]) -> None:
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SCHEDULES: schedules}
    )


def register_schedule_services(hass: HomeAssistant) -> None:
    async def _add(call: ServiceCall) -> ServiceResponse:
        entry, feeder = _entry_and_feeder(hass, call.data["device_id"])
        sched = Schedule.from_dict(
            {
                "id": uuid.uuid4().hex,
                "name": call.data["name"].strip(),
                "device_sn": feeder.serial,
                "weekdays": call.data["weekdays"],
                "time": call.data["time"],
                "plate": call.data["plate"],
                "duration": call.data["duration"],
            }
        )
        _store_enabled(entry, feeder.serial, sched.id, call.data.get("enabled", True))
        _write(hass, entry, [*entry.options.get(CONF_SCHEDULES, []), sched.to_dict()])
        return {"schedule_id": sched.id}

    async def _update(call: ServiceCall) -> None:
        entry, raw = _find_schedule(hass, call.data["schedule_id"])
        changes = {k: v for k, v in call.data.items() if k in FIELDS_KEYS}
        if "name" in changes:
            changes["name"] = changes["name"].strip()
        updated = Schedule.from_dict({**raw, **changes}).to_dict()
        if "enabled" in call.data:
            _store_enabled(entry, updated["device_sn"], updated["id"], call.data["enabled"])
        if updated != raw:
            _write(
                hass,
                entry,
                [updated if s.get("id") == raw["id"] else s for s in entry.options[CONF_SCHEDULES]],
            )

    async def _delete(call: ServiceCall) -> None:
        entry, raw = _find_schedule(hass, call.data["schedule_id"])
        feeder = entry.runtime_data.feeders.get(raw.get("device_sn", ""))
        if feeder is not None and feeder.schedule_enabled.pop(raw["id"], None) is not None:
            feeder.save()
        _write(
            hass,
            entry,
            [s for s in entry.options[CONF_SCHEDULES] if s.get("id") != raw["id"]],
        )

    hass.services.async_register(
        DOMAIN, SERVICE_ADD_SCHEDULE, _add, schema=ADD_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(DOMAIN, SERVICE_UPDATE_SCHEDULE, _update, schema=UPDATE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_DELETE_SCHEDULE, _delete, schema=DELETE_SCHEMA)


FIELDS_KEYS = {"name", "weekdays", "time", "plate", "duration"}
