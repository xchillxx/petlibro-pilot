"""Eigene Dashboard-Karte ausliefern und ihr die Geräte beschreiben."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.loader import async_get_integration

from .const import CARD_URL, DOMAIN, LITTER_CARD_URL
from .feeder import describe_source

_LOGGER = logging.getLogger(__name__)

CARD_FILE = Path(__file__).parent / "frontend" / "petlibro-pilot-card.js"
LITTER_CARD_FILE = Path(__file__).parent / "frontend" / "petlibro-litter-card.js"


async def async_register_card(hass: HomeAssistant) -> None:
    """Karte als statische Datei bereitstellen und automatisch im Frontend laden."""
    if getattr(hass, "http", None) is None:
        return  # z. B. in Tests ohne HTTP-Server
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig
    except ImportError:  # pragma: no cover
        return
    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=False),
            StaticPathConfig(LITTER_CARD_URL, str(LITTER_CARD_FILE), cache_headers=False),
        ]
    )
    try:
        add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
        add_extra_js_url(hass, f"{LITTER_CARD_URL}?v={integration.version}")
    except KeyError:
        _LOGGER.warning("Frontend nicht geladen – Petlibro-Karte muss als Ressource eingetragen werden")


@callback
def describe_devices(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Alle Wet Feeder mit ihren Entitäten (nach Schlüssel) und Zeitplänen."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    result: list[dict[str, Any]] = []
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        data = entry.runtime_data
        entries = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        for serial, feeder in data.feeders.items():
            device = next(
                (
                    d
                    for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
                    if (DOMAIN, serial) in d.identifiers
                ),
                None,
            )
            prefix = f"{serial}_"
            entities = {
                e.unique_id[len(prefix):]: e.entity_id
                for e in entries
                if e.unique_id.startswith(prefix)
            }
            schedules = [
                {
                    **s.to_dict(),
                    "enabled": feeder.schedule_enabled.get(s.id, True),
                    "entity_id": entities.get(f"schedule_{s.id}"),
                }
                for s in data.schedules_for(serial)
            ]
            result.append(
                {
                    "device_id": device.id if device else None,
                    "serial": serial,
                    "name": feeder.name,
                    "model": feeder.device.get("productName"),
                    "entities": {k: v for k, v in entities.items() if not k.startswith("schedule_")},
                    "schedules": schedules,
                    "history": [
                        {**item, "reason": describe_source(item.get("source"))}
                        for item in feeder.history
                    ],
                    "open_reason": feeder.open_reason,
                    "external": bool((feeder.active or {}).get("external")),
                    "eating_today_min": feeder.eating_today_min,
                    "eating_count_today": feeder.eating_count_today,
                    "active_eaten_s": feeder.active_eaten_seconds,
                    "trays": {
                        str(p): {
                            "eaten_s": feeder.tray_eaten_seconds(p),
                            "refilled_at": feeder.tray_refilled.get(p),
                        }
                        for p in (1, 2, 3)
                    },
                    "manual_plate": feeder.manual_plate,
                    "manual_duration": feeder.manual_duration,
                }
            )
    return result


def _device_id(hass: HomeAssistant, entry_id: str, serial: str) -> str | None:
    dev_reg = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(dev_reg, entry_id):
        if (DOMAIN, serial) in device.identifiers:
            return device.id
    return None


@callback
def describe_litters(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Alle Katzenklos mit Entitäten (nach Schlüssel), Protokoll und Wartung."""
    ent_reg = er.async_get(hass)
    result: list[dict[str, Any]] = []
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        entries = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        for serial, litter in entry.runtime_data.litters.items():
            prefix = f"{serial}_"
            result.append(
                {
                    "device_id": _device_id(hass, entry.entry_id, serial),
                    "serial": serial,
                    "name": litter.name,
                    "model": litter.device.get("productName"),
                    "entities": {
                        e.unique_id[len(prefix):]: e.entity_id
                        for e in entries
                        if e.unique_id.startswith(prefix)
                    },
                    "timeline": litter.timeline,
                    "visits": litter.visits[:60],
                    "maintenance": {
                        "cleaning": [litter.days("remainingCleaningDays"), litter.real.get("machineCleaningFrequency")],
                        "filter": [litter.days("remainingReplacementDays"), litter.real.get("filterReplacementFrequency")],
                        "mat": [litter.days("remainingMatDays"), litter.real.get("matReplacementFrequency")],
                    },
                }
            )
    return result


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/litter_boxes"})
@callback
def ws_litter_boxes(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    connection.send_result(msg["id"], describe_litters(hass))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/devices"})
@callback
def ws_devices(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    connection.send_result(msg["id"], describe_devices(hass))


@callback
def register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_devices)
    websocket_api.async_register_command(hass, ws_litter_boxes)
