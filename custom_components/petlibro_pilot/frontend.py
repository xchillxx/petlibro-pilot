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

from .const import CARD_URL, DOMAIN
from .feeder import describe_source

_LOGGER = logging.getLogger(__name__)

CARD_FILE = Path(__file__).parent / "frontend" / "petlibro-pilot-card.js"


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
        [StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=False)]
    )
    try:
        add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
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
                    "manual_plate": feeder.manual_plate,
                    "manual_duration": feeder.manual_duration,
                }
            )
    return result


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/devices"})
@callback
def ws_devices(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    connection.send_result(msg["id"], describe_devices(hass))


@callback
def register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_devices)
