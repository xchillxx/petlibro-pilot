"""Wochentags-Zeitpläne: Datenmodell und Berechnung des nächsten Termins (ohne HA-Abhängigkeit)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
import uuid

from .const import DEFAULT_DURATION_MIN, MAX_DURATION_MIN, MIN_DURATION_MIN, PLATES, WEEKDAYS


@dataclass(frozen=True)
class Schedule:
    """Ein Zeitplan: an gewählten Wochentagen zur Uhrzeit Kachel X für N Minuten öffnen."""

    id: str
    name: str
    device_sn: str
    weekdays: tuple[str, ...]
    time: time
    plate: int
    duration: int = DEFAULT_DURATION_MIN

    @classmethod
    def from_dict(cls, data: dict) -> Schedule:
        weekdays = tuple(d for d in WEEKDAYS if d in (data.get("weekdays") or []))
        plate = int(data.get("plate", 1))
        if plate not in PLATES:
            raise ValueError(f"Kachel {plate} gibt es nicht")
        duration = int(data.get("duration", DEFAULT_DURATION_MIN))
        duration = max(MIN_DURATION_MIN, min(MAX_DURATION_MIN, duration))
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex),
            name=str(data.get("name") or "Zeitplan"),
            device_sn=str(data.get("device_sn") or ""),
            weekdays=weekdays,
            time=parse_time(str(data.get("time", "08:00"))),
            plate=plate,
            duration=duration,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "device_sn": self.device_sn,
            "weekdays": list(self.weekdays),
            "time": self.time.strftime("%H:%M"),
            "plate": self.plate,
            "duration": self.duration,
        }

    def runs_on(self, moment: datetime) -> bool:
        return WEEKDAYS[moment.weekday()] in self.weekdays

    def next_run(self, now: datetime) -> datetime | None:
        """Nächster Start nach `now` (lokale, zeitzonenbehaftete Zeit), höchstens 8 Tage voraus."""
        if not self.weekdays:
            return None
        for offset in range(8):
            day = (now + timedelta(days=offset)).date()
            candidate = datetime.combine(day, self.time, tzinfo=now.tzinfo)
            if candidate > now and WEEKDAYS[candidate.weekday()] in self.weekdays:
                return candidate
        return None

    def describe(self) -> str:
        days = ", ".join(WEEKDAY_SHORT_DE[d] for d in self.weekdays) or "kein Tag"
        return (
            f"{self.name}: {days} {self.time.strftime('%H:%M')} · "
            f"Kachel {self.plate} · {self.duration} min"
        )


WEEKDAY_SHORT_DE = {
    "mon": "Mo",
    "tue": "Di",
    "wed": "Mi",
    "thu": "Do",
    "fri": "Fr",
    "sat": "Sa",
    "sun": "So",
}


def parse_time(value: str) -> time:
    """Akzeptiert HH:MM und HH:MM:SS (TimeSelector liefert Sekunden mit)."""
    parts = value.strip().split(":")
    if len(parts) < 2:
        raise ValueError(f"Uhrzeit {value!r} ungültig")
    return time(int(parts[0]), int(parts[1]))


def next_feeding(
    schedules: list[Schedule], now: datetime, is_enabled
) -> tuple[datetime, Schedule] | None:
    """Frühester Termin aller aktiven Zeitpläne; `is_enabled(schedule) -> bool`."""
    best: tuple[datetime, Schedule] | None = None
    for sched in schedules:
        if not is_enabled(sched):
            continue
        when = sched.next_run(now)
        if when and (best is None or when < best[0]):
            best = (when, sched)
    return best
