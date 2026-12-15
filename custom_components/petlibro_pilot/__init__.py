"""Petlibro Pilot – Wet Feeder mit Wochentags-Zeitplänen in Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .api import PetlibroApi
from .const import (
    CONF_COUNTRY,
    CONF_SCHEDULES,
    CONF_TOKEN,
    DOMAIN,
    LOGIN_COUNTRY,
    MAX_DURATION_MIN,
    MIN_DURATION_MIN,
    PLATES,
    SERVICE_CLOSE,
    SERVICE_OPEN,
    SERVICE_PLAY_SOUND,
    SERVICE_ROTATE,
    STORAGE_VERSION,
)
from .coordinator import PetlibroCoordinator
from .feeder import WetFeeder
from .frontend import async_register_card, register_websocket
from .litter import LitterBox
from .schedule import Schedule
from .schedule_services import register_schedule_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class PetlibroData:
    api: PetlibroApi
    coordinator: PetlibroCoordinator
    feeders: dict[str, WetFeeder]
    schedules: list[Schedule]
    options_snapshot: dict
    store: Store | None = None
    unsubs: list = field(default_factory=list)
    litters: dict[str, LitterBox] = field(default_factory=dict)

    def schedules_for(self, serial: str) -> list[Schedule]:
        return [s for s in self.schedules if s.device_sn == serial]


type PetlibroConfigEntry = ConfigEntry[PetlibroData]


def load_schedules(entry: ConfigEntry, feeder_serials: list[str]) -> list[Schedule]:
    """Zeitpläne aus den Optionen; ohne Gerät → das einzige vorhandene Gerät."""
    result = []
    for raw in entry.options.get(CONF_SCHEDULES, []):
        try:
            sched = Schedule.from_dict(raw)
        except (ValueError, TypeError) as err:
            _LOGGER.warning("Zeitplan %s ungültig: %s", raw, err)
            continue
        if not sched.device_sn and len(feeder_serials) == 1:
            sched = Schedule.from_dict({**sched.to_dict(), "device_sn": feeder_serials[0]})
        result.append(sched)
    return result


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    _register_services(hass)
    register_schedule_services(hass)
    register_websocket(hass)
    await async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PetlibroConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    api = PetlibroApi(
        session,
        entry.data[CONF_EMAIL],
        entry.data[CONF_PASSWORD],
        hass.config.time_zone,
        token=entry.data.get(CONF_TOKEN),
        country=entry.data.get(CONF_COUNTRY, LOGIN_COUNTRY),
    )

    @callback
    def _save_token(token: str) -> None:
        if entry.data.get(CONF_TOKEN) != token:
            hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_TOKEN: token})

    api.on_token_change = _save_token

    coordinator = PetlibroCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()

    store: Store[dict] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
    saved = await store.async_load() or {}
    feeders: dict[str, WetFeeder] = {}

    def _save() -> None:
        store.async_delay_save(lambda: {sn: f.export_state() for sn, f in feeders.items()}, 1)

    for serial in coordinator.serials("feeder"):
        feeder = WetFeeder(hass, api, coordinator, serial, _save)
        await feeder.async_restore(saved.get(serial))
        feeders[serial] = feeder

    if coordinator.other_devices:
        _LOGGER.info(
            "Petlibro: %s weitere Geräte ignoriert (unterstützt: Wet Feeder, Katzenklo): %s",
            len(coordinator.other_devices),
            ", ".join(d.get("productName", "?") for d in coordinator.other_devices),
        )

    data = PetlibroData(
        api=api,
        coordinator=coordinator,
        feeders=feeders,
        schedules=load_schedules(entry, list(feeders)),
        options_snapshot=dict(entry.options),
        store=store,
    )
    data.litters = {
        serial: LitterBox(hass, api, coordinator, serial) for serial in coordinator.serials("litter")
    }
    entry.runtime_data = data
    _arm_schedules(hass, data)
    for litter in data.litters.values():
        entry.async_on_unload(coordinator.async_add_listener(litter.handle_cloud_update))
        litter.handle_cloud_update()
    for feeder in feeders.values():
        entry.async_on_unload(coordinator.async_add_listener(feeder.handle_cloud_update))
        feeder.handle_cloud_update()

    @callback
    def _on_stop(_event: Event) -> None:
        # Laufende Schließversuche nicht bis zum Ende des HA-Stopps hängen lassen;
        # nach dem Neustart übernimmt async_restore.
        for feeder in feeders.values():
            feeder.shutdown()

    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _on_stop))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


def _arm_schedules(hass: HomeAssistant, data: PetlibroData) -> None:
    for sched in data.schedules:
        feeder = data.feeders.get(sched.device_sn)
        if feeder is None:
            _LOGGER.warning("Zeitplan %s: Gerät %s nicht gefunden", sched.name, sched.device_sn)
            continue

        @callback
        def _fire(now: datetime, sched: Schedule = sched, feeder: WetFeeder = feeder) -> None:
            local = dt_util.as_local(now)
            if not sched.runs_on(local):
                return
            if not feeder.schedules_enabled or not feeder.schedule_enabled.get(sched.id, True):
                _LOGGER.debug("Zeitplan %s übersprungen (aus)", sched.name)
                return
            _LOGGER.info("Zeitplan %s startet", sched.describe())
            hass.async_create_task(_run_schedule(feeder, sched))

        data.unsubs.append(
            async_track_time_change(
                hass, _fire, hour=sched.time.hour, minute=sched.time.minute, second=0
            )
        )


async def _run_schedule(feeder: WetFeeder, sched: Schedule) -> None:
    try:
        await feeder.async_open(sched.plate, sched.duration, source=f"zeitplan:{sched.name}")
    except Exception:  # noqa: BLE001 - bereits gemeldet, Zeitplan soll weiterlaufen
        _LOGGER.debug("Zeitplan %s fehlgeschlagen", sched.name, exc_info=True)


async def _async_update_listener(hass: HomeAssistant, entry: PetlibroConfigEntry) -> None:
    # Token-Updates ändern nur entry.data → kein Neuladen nötig.
    if dict(entry.options) != entry.runtime_data.options_snapshot:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PetlibroConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        data = entry.runtime_data
        for unsub in data.unsubs:
            unsub()
        for feeder in data.feeders.values():
            feeder.shutdown()
        if data.store is not None:
            await data.store.async_save({sn: f.export_state() for sn, f in data.feeders.items()})
    return unloaded


# --- Dienste ------------------------------------------------------------------


def _feeder_for_device(hass: HomeAssistant, device_id: str) -> WetFeeder:
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        raise ServiceValidationError(f"Gerät {device_id} unbekannt")
    serials = {ident[1] for ident in device.identifiers if ident[0] == DOMAIN}
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        for serial in serials:
            if serial in entry.runtime_data.feeders:
                return entry.runtime_data.feeders[serial]
    raise ServiceValidationError("Das Gerät ist kein Petlibro-Pilot-Wet-Feeder")


def _register_services(hass: HomeAssistant) -> None:
    plate = vol.All(vol.Coerce(int), vol.In(PLATES))

    async def _open(call: ServiceCall) -> None:
        feeder = _feeder_for_device(hass, call.data["device_id"])
        duration = call.data.get("duration", feeder.manual_duration)
        await feeder.async_open(call.data["plate"], duration, source="dienst")

    async def _close(call: ServiceCall) -> None:
        await _feeder_for_device(hass, call.data["device_id"]).async_close(source="dienst")

    async def _rotate(call: ServiceCall) -> None:
        await _feeder_for_device(hass, call.data["device_id"]).async_rotate_to(call.data["plate"])

    hass.services.async_register(
        DOMAIN,
        SERVICE_OPEN,
        _open,
        schema=vol.Schema(
            {
                vol.Required("device_id"): cv.string,
                vol.Required("plate"): plate,
                vol.Optional("duration"): vol.All(
                    vol.Coerce(int), vol.Range(min=MIN_DURATION_MIN, max=MAX_DURATION_MIN)
                ),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN, SERVICE_CLOSE, _close, schema=vol.Schema({vol.Required("device_id"): cv.string})
    )

    async def _sound(call: ServiceCall) -> None:
        await _feeder_for_device(hass, call.data["device_id"]).async_feed_audio()

    hass.services.async_register(
        DOMAIN, SERVICE_PLAY_SOUND, _sound, schema=vol.Schema({vol.Required("device_id"): cv.string})
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ROTATE,
        _rotate,
        schema=vol.Schema({vol.Required("device_id"): cv.string, vol.Required("plate"): plate}),
    )
