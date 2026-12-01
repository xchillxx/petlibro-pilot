"""Arbeitsprotokoll der Cloud (`device/workRecord/list`) auswerten.

Das Protokoll enthält jedes Öffnen/Schließen des Deckels – egal ob aus Home Assistant,
der Petlibro-App oder dem Gerät selbst – und jeden Fressbesuch (Radar) mit Dauer.
Beispiele (Polar Wet Food Feeder, 12/2026):

- WET_GRAIN_EVENT / DEVICE_MANUAL_GRAIN_OPEN_DOOR_EVENT – Deckel geöffnet
- GRAIN_OUTPUT_SUCCESS / MANUAL_FEEDING_SUCCESS – Deckel geschlossen
- WET_GRAIN_EVENT / MANUAL_FEEDING_AUTO_SUCCESS – nach 4 h automatisch geschlossen
- DETECTION_EVENT / PET_DETECT_LEAVE_EVENT, params {"seconds": "01m05s"} – gefressen
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import re
from typing import Any

from homeassistant.util import dt as dt_util

OPEN = "open"
CLOSED = "closed"


@dataclass(frozen=True)
class DoorEvent:
    kind: str  # OPEN / CLOSED
    at: datetime
    event_type: str

    @property
    def auto(self) -> bool:
        return "AUTO" in self.event_type


def flatten(work: Any) -> list[dict[str, Any]]:
    """Tagesgruppen [{recordTime, workRecords: [...]}] → Einträge, neueste zuerst."""
    items: list[dict[str, Any]] = []
    groups = work if isinstance(work, list) else []
    if isinstance(work, dict):
        for key in ("list", "records", "data"):
            if isinstance(work.get(key), list):
                groups = work[key]
                break
    for group in groups:
        if not isinstance(group, dict):
            continue
        inner = group.get("workRecords")
        if isinstance(inner, list):
            items.extend(r for r in inner if isinstance(r, dict))
        elif "eventType" in group:
            items.append(group)
    items = [r for r in items if isinstance(r.get("recordTime"), (int, float))]
    items.sort(key=lambda r: r["recordTime"], reverse=True)
    return items


def record_time(record: dict[str, Any]) -> datetime:
    return dt_util.utc_from_timestamp(record["recordTime"] / 1000)


def door_kind(record: dict[str, Any]) -> str | None:
    event = str(record.get("eventType") or "").upper()
    kind = str(record.get("type") or "").upper()
    if "OPEN_DOOR" in event:
        return OPEN
    if (
        "CLOSE_DOOR" in event
        or event.endswith("FEEDING_SUCCESS")
        or event.endswith("AUTO_SUCCESS")
        or kind == "GRAIN_OUTPUT_SUCCESS"
    ):
        return CLOSED
    return None


def latest_door_event(records: list[dict[str, Any]]) -> DoorEvent | None:
    for record in records:
        kind = door_kind(record)
        if kind is not None:
            return DoorEvent(kind, record_time(record), str(record.get("eventType") or ""))
    return None


_DURATION = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$")


def parse_seconds(value: Any) -> int | None:
    """„01m05s“, „60s“, „1h02m“ oder Zahl → Sekunden."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    if not isinstance(value, str):
        return None
    text = value.strip().lower().replace(" ", "")
    if text.isdigit():
        return int(text)
    match = _DURATION.match(text)
    if not match or not any(match.groups()):
        return None
    h, m, s = (int(g) if g else 0 for g in match.groups())
    return h * 3600 + m * 60 + s


def eating_visits(records: list[dict[str, Any]]) -> list[tuple[datetime, int]]:
    """Fressbesuche (Zeitpunkt, Sekunden), neueste zuerst."""
    visits: list[tuple[datetime, int]] = []
    for record in records:
        if "PET_DETECT" not in str(record.get("eventType") or "").upper():
            continue
        params = record.get("params")
        if isinstance(params, str):
            try:
                params = json.loads(params)
            except ValueError:
                params = {}
        seconds = parse_seconds((params or {}).get("seconds")) if isinstance(params, dict) else None
        if seconds is not None:
            visits.append((record_time(record), seconds))
    return visits


def eaten_between(
    visits: list[tuple[datetime, int]], start: datetime, end: datetime | None
) -> int:
    """Summe der Fressbesuche, die in [start, end] enden (Radar meldet beim Weggehen)."""
    return sum(s for at, s in visits if at >= start and (end is None or at <= end))
