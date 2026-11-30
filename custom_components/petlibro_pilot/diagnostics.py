"""Diagnose-Download (Rohdaten der Cloud, Zugangsdaten geschwärzt)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from . import PetlibroConfigEntry
from .const import CONF_TOKEN

TO_REDACT = {
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_TOKEN,
    "mac",
    "wifiSsid",
    "ip",
    "userId",
    "memberId",
    "shareId",
    "email",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PetlibroConfigEntry
) -> dict[str, Any]:
    data = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "devices": async_redact_data(data.coordinator.data or {}, TO_REDACT),
        "other_devices": async_redact_data(data.coordinator.other_devices, TO_REDACT),
        "feeders": {sn: f.export_state() for sn, f in data.feeders.items()},
    }
