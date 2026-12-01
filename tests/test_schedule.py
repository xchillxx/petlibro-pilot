from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.petlibro_pilot.schedule import Schedule, next_feeding, parse_time

TZ = ZoneInfo("Europe/Berlin")


def make(**kw):
    base = {"id": "a", "name": "Früh", "device_sn": "SN", "weekdays": ["mon", "wed"],
            "time": "07:30", "plate": 2, "duration": 45}
    base.update(kw)
    return Schedule.from_dict(base)


def test_parse_time_with_seconds():
    assert parse_time("07:30:00").strftime("%H:%M") == "07:30"


def test_next_run_same_day_later():
    s = make()
    now = datetime(2026, 11, 30, 6, 0, tzinfo=TZ)  # Montag
    assert s.next_run(now) == datetime(2026, 11, 30, 7, 30, tzinfo=TZ)


def test_next_run_skips_to_next_weekday():
    s = make()
    now = datetime(2026, 11, 30, 7, 30, tzinfo=TZ)  # genau Startzeit → nächster Termin Mittwoch
    assert s.next_run(now) == datetime(2026, 12, 2, 7, 30, tzinfo=TZ)


def test_next_run_wraps_week():
    s = make(weekdays=["mon"])
    now = datetime(2026, 11, 30, 8, 0, tzinfo=TZ)
    assert s.next_run(now) == datetime(2026, 12, 7, 7, 30, tzinfo=TZ)


def test_no_weekdays_no_run():
    assert make(weekdays=[]).next_run(datetime(2026, 11, 30, tzinfo=TZ)) is None


def test_invalid_plate():
    with pytest.raises(ValueError):
        make(plate=4)


def test_duration_clamped():
    assert make(duration=5000).duration == 720
    assert make(duration=0).duration == 1


def test_roundtrip_and_weekday_order():
    s = make(weekdays=["sun", "mon"])
    assert s.weekdays == ("mon", "sun")
    assert Schedule.from_dict(s.to_dict()) == s


def test_next_feeding_respects_enabled():
    a = make(id="a", time="07:30", weekdays=["mon"])
    b = make(id="b", time="09:00", weekdays=["mon"])
    now = datetime(2026, 11, 30, 6, 0, tzinfo=TZ)
    assert next_feeding([a, b], now, lambda s: True)[1].id == "a"
    assert next_feeding([a, b], now, lambda s: s.id != "a")[1].id == "b"
    assert next_feeding([a, b], now, lambda s: False) is None


def test_describe_german():
    assert make().describe() == "Früh: Mo, Mi 07:30 · Kachel 2 · 45 min"


def test_parse_seconds():
    from custom_components.petlibro_pilot.records import parse_seconds

    assert parse_seconds("01m05s") == 65
    assert parse_seconds("60s") == 60
    assert parse_seconds("05s") == 5
    assert parse_seconds("1h02m") == 3720
    assert parse_seconds(42) == 42
    assert parse_seconds("abc") is None
