"""Integrationstests mit simulierter Cloud."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.petlibro_pilot.const import DOMAIN

from . import fake_api
from .fake_api import FakeApi, FakeCloud

SN = "AF0001"


async def _no_pause(_seconds):
    return None


@pytest.fixture(autouse=True)
def fake_cloud():
    fake_api.CLOUD = FakeCloud()
    with (
        patch("custom_components.petlibro_pilot.PetlibroApi", FakeApi),
        patch("custom_components.petlibro_pilot.config_flow.PetlibroApi", FakeApi),
        patch("custom_components.petlibro_pilot.feeder._pause", _no_pause),
    ):
        yield fake_api.CLOUD


def entity_id(hass, platform, key):
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{SN}_{key}")


async def setup_entry(hass, options=None, stored=None, hass_storage=None):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="a@b.de",
        data={"email": "a@b.de", "password": "geheim", "token": "tok"},
        options=options or {"schedules": []},
    )
    entry.add_to_hass(hass)
    if stored is not None and hass_storage is not None:
        hass_storage[f"{DOMAIN}.{entry.entry_id}"] = {"version": 1, "key": "x", "data": stored}
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_config_flow(hass: HomeAssistant, fake_cloud):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "falsch"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "geheim"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["token"] == "tok"
    assert result["options"] == {"schedules": []}


async def test_only_wet_feeder_gets_entities(hass, fake_cloud):
    await setup_entry(hass)
    devices = dr.async_entries_for_config_entry(
        dr.async_get(hass), hass.config_entries.async_entries(DOMAIN)[0].entry_id
    )
    assert sorted(d.name for d in devices) == ["Katzen-Bar", "Klo"]
    assert hass.states.get(entity_id(hass, "sensor", "plate_position")).state == "1"
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "geschlossen"


async def test_open_selected_plate_then_auto_close(hass, fake_cloud):
    await setup_entry(hass)
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": entity_id(hass, "select", "plate"), "option": "3"}, blocking=True,
    )
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": entity_id(hass, "number", "duration"), "value": 10}, blocking=True,
    )
    events = []
    hass.bus.async_listen(f"{DOMAIN}_feed", lambda e: events.append(e.data["action"]))
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id(hass, "button", "open")}, blocking=True
    )
    await hass.async_block_till_done()
    # 1 → 2 → 3, dann öffnen
    assert fake_cloud.calls == [("rotate", 1), ("rotate", 2), ("open", 3)]
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "offen"
    assert hass.states.get(entity_id(hass, "binary_sensor", "open_state")).state == "on"
    close_at = hass.states.get(entity_id(hass, "sensor", "close_at")).state
    assert close_at not in ("unknown", "unavailable")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=9))
    await hass.async_block_till_done()
    assert ("close", 500) not in fake_cloud.calls

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=11))
    await hass.async_block_till_done()
    assert fake_cloud.calls[-1] == ("close", 500)
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "geschlossen"
    assert events == ["opened", "closed"]


async def test_open_service_and_rotate_guard(hass, fake_cloud):
    await setup_entry(hass)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, SN)})
    await hass.services.async_call(
        DOMAIN, "open_plate", {"device_id": device.id, "plate": 2, "duration": 5}, blocking=True
    )
    assert fake_cloud.calls == [("rotate", 1), ("open", 2)]
    # Drehen bei offenem Deckel: Fütterung läuft weiter, offene Kachel wechselt.
    feeder = hass.config_entries.async_entries(DOMAIN)[0].runtime_data.feeders[SN]
    await hass.services.async_call(
        DOMAIN, "rotate_to", {"device_id": device.id, "plate": 3}, blocking=True
    )
    assert fake_cloud.calls[2:] == [("rotate", 2)]
    assert feeder.is_open and feeder.active["plate"] == 3
    assert feeder.active["plates"] == [2, 3]
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id(hass, "button", "rotate")}, blocking=True
    )
    assert feeder.is_open and feeder.active["plate"] == 1
    # Neue Öffnung schließt die laufende zuerst.
    await hass.services.async_call(
        DOMAIN, "open_plate", {"device_id": device.id, "plate": 1, "duration": 5}, blocking=True
    )
    assert fake_cloud.calls[-2:] == [("close", 500), ("open", 1)]
    assert feeder.history[0]["plates"] == [2, 3, 1]
    await hass.services.async_call(DOMAIN, "close", {"device_id": device.id}, blocking=True)
    assert fake_cloud.calls[-1] == ("close", 501)


async def test_options_flow_add_edit_delete(hass, fake_cloud):
    entry = await setup_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["add"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "add"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "Abend", "weekdays": [], "time": "18:00:00", "plate": "2", "duration": 20},
    )
    assert result["errors"] == {"weekdays": "no_weekday"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "Abend", "weekdays": ["sat", "sun"], "time": "18:00:00", "plate": "2", "duration": 20},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    sched = entry.options["schedules"][0]
    assert sched | {"id": "x"} == {
        "id": "x", "name": "Abend", "device_sn": SN, "weekdays": ["sat", "sun"],
        "time": "18:00", "plate": 2, "duration": 20,
    }
    switch_id = er.async_get(hass).async_get_entity_id("switch", DOMAIN, f"{SN}_schedule_{sched['id']}")
    assert hass.states.get(switch_id).state == "on"

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "edit"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"schedule": sched["id"]})
    assert result["step_id"] == "edit_form"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "Abend", "weekdays": ["fri"], "time": "19:15", "plate": "3", "duration": 15},
    )
    await hass.async_block_till_done()
    assert entry.options["schedules"][0]["weekdays"] == ["fri"]
    assert entry.options["schedules"][0]["id"] == sched["id"]

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "delete"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"schedules": [sched["id"]]})
    await hass.async_block_till_done()
    assert entry.options["schedules"] == []


async def test_schedule_fires_only_on_weekday_and_when_enabled(hass, fake_cloud, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-11-30 06:00:00+01:00")  # Montag
    sched = {"id": "s1", "name": "Früh", "device_sn": SN, "weekdays": ["mon"],
             "time": "07:00", "plate": 2, "duration": 30}
    await setup_entry(hass, options={"schedules": [sched]})
    nxt = hass.states.get(entity_id(hass, "sensor", "next_feeding"))
    assert dt_util.parse_datetime(nxt.state) == dt_util.parse_datetime("2026-11-30T06:00:00+00:00")
    assert nxt.attributes["kachel"] == 2

    freezer.move_to("2026-11-30 07:00:00+01:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert fake_cloud.calls == [("rotate", 1), ("open", 2)]

    freezer.move_to("2026-11-30 07:31:00+01:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert fake_cloud.calls[-1] == ("close", 500)

    # Dienstag: nichts
    freezer.move_to("2026-12-01 07:00:00+01:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(fake_cloud.calls) == 3

    # Nächster Montag, aber Zeitplan aus
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": entity_id(hass, "switch", "schedule_s1")}, blocking=True
    )
    freezer.move_to("2026-12-07 07:00:00+01:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(fake_cloud.calls) == 3
    assert hass.states.get(entity_id(hass, "sensor", "next_feeding")).state == "unknown"


async def test_restore_overdue_open_closes(hass, fake_cloud, hass_storage):
    fake_cloud.feed_id = 77
    past = (dt_util.utcnow() - timedelta(minutes=5)).isoformat()
    stored = {SN: {"active": {"plate": 2, "feed_id": 77, "opened_at": past, "close_at": past,
                              "duration": 10, "source": "knopf"},
                   "schedules_enabled": True, "schedule_enabled": {},
                   "manual_plate": 2, "manual_duration": 15}}
    await setup_entry(hass, stored=stored, hass_storage=hass_storage)
    await hass.async_block_till_done()
    assert fake_cloud.calls == [("close", 77)]
    assert hass.states.get(entity_id(hass, "select", "plate")).state == "2"
    assert hass.states.get(entity_id(hass, "number", "duration")).state == "15"


async def test_restore_running_open_keeps_timer(hass, fake_cloud, hass_storage):
    fake_cloud.feed_id = 88
    now = dt_util.utcnow()
    stored = {SN: {"active": {"plate": 1, "feed_id": 88, "opened_at": now.isoformat(),
                              "close_at": (now + timedelta(minutes=10)).isoformat(),
                              "duration": 10, "source": "knopf"}}}
    await setup_entry(hass, stored=stored, hass_storage=hass_storage)
    assert fake_cloud.calls == []
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "offen"
    async_fire_time_changed(hass, now + timedelta(minutes=11))
    await hass.async_block_till_done()
    assert fake_cloud.calls == [("close", 88)]


async def test_close_failure_keeps_open_and_retries(hass, fake_cloud):
    await setup_entry(hass)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, SN)})
    await hass.services.async_call(
        DOMAIN, "open_plate", {"device_id": device.id, "plate": 1, "duration": 1}, blocking=True
    )
    fake_cloud.fail_stop = 3
    events = []
    hass.bus.async_listen(f"{DOMAIN}_feed", lambda e: events.append(e.data["action"]))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=2))
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "offen"
    assert events == ["failed"]
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=8))
    await hass.async_block_till_done()
    assert fake_cloud.calls[-1] == ("close", 500)
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "geschlossen"


async def test_config_flow_falls_back_to_ha_country(hass, fake_cloud):
    hass.config.country = "DE"
    fake_cloud.only_country = "DE"
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "geheim"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["country"] == "DE"
    assert fake_cloud.logins == ["US", "DE"]


async def test_config_flow_reports_missing_devices(hass, fake_cloud):
    hass.config.country = "DE"
    fake_cloud.only_country = "XX"
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "geheim"}
    )
    assert result["errors"] == {"base": "no_devices"}

    fake_cloud.only_country = None
    fake_cloud.devices = [fake_cloud.devices[1]]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "geheim"}
    )
    assert result["errors"] == {"base": "no_wet_feeder"}
    assert result["description_placeholders"]["found"] == "Brunnen (Dockstream Smart Fountain)"


async def test_config_flow_login_error_us_then_de_works(hass, fake_cloud):
    hass.config.country = "DE"
    fake_cloud.login_errors = {"US": "Login fehlgeschlagen (1105: REGION)"}
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "geheim"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["country"] == "DE"


async def test_config_flow_shows_cloud_error(hass, fake_cloud):
    hass.config.country = "DE"
    fake_cloud.login_errors = {"US": "Login fehlgeschlagen (1105: REGION)", "DE": "Login fehlgeschlagen (1106: X)"}
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "geheim"}
    )
    assert result["errors"] == {"base": "cannot_connect"}
    assert result["description_placeholders"]["detail"] == (
        "US: Login fehlgeschlagen (1105: REGION); DE: Login fehlgeschlagen (1106: X)"
    )


async def test_long_password_is_tried(hass, fake_cloud):
    fake_cloud.password = "x" * 25
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "y" * 25}
    )
    assert result["errors"] == {"base": "password_too_long"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.de", "password": "x" * 25}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_schedule_services_and_websocket(hass, fake_cloud, hass_ws_client):
    entry = await setup_entry(hass)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, SN)})
    res = await hass.services.async_call(
        DOMAIN, "add_schedule",
        {"device_id": device.id, "name": "Frühstück", "weekdays": ["mon", "tue"], "time": "07:15:00",
         "plate": 2, "duration": 25, "enabled": False},
        blocking=True, return_response=True,
    )
    await hass.async_block_till_done()
    sid = res["schedule_id"]
    assert entry.options["schedules"] == [
        {"id": sid, "name": "Frühstück", "device_sn": SN, "weekdays": ["mon", "tue"],
         "time": "07:15", "plate": 2, "duration": 25}
    ]
    sw = entity_id(hass, "switch", f"schedule_{sid}")
    assert hass.states.get(sw).state == "off"

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/devices"})
    msg = await client.receive_json()
    dev = msg["result"][0]
    assert dev["device_id"] == device.id
    assert dev["entities"]["open"] == entity_id(hass, "button", "open")
    assert dev["schedules"][0]["entity_id"] == sw
    assert dev["schedules"][0]["enabled"] is False

    # nur einschalten: keine Optionsänderung, Schalter folgt sofort
    await hass.services.async_call(DOMAIN, "update_schedule", {"schedule_id": sid, "enabled": True}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(sw).state == "on"

    await hass.services.async_call(
        DOMAIN, "update_schedule", {"schedule_id": sid, "time": "08:00", "plate": 3}, blocking=True
    )
    await hass.async_block_till_done()
    assert entry.options["schedules"][0]["time"] == "08:00"
    assert entry.options["schedules"][0]["plate"] == 3
    assert hass.states.get(sw).state == "on"

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "update_schedule", {"schedule_id": "gibtsnicht", "plate": 1}, blocking=True)

    await hass.services.async_call(DOMAIN, "delete_schedule", {"schedule_id": sid}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options["schedules"] == []
    assert hass.states.get(sw) is None or hass.states.get(sw).state == "unavailable"


async def test_history_and_sound(hass, fake_cloud):
    await setup_entry(hass)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, SN)})
    await hass.services.async_call(DOMAIN, "open_plate", {"device_id": device.id, "plate": 2, "duration": 3}, blocking=True)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=4))
    await hass.async_block_till_done()
    last = hass.states.get(entity_id(hass, "sensor", "last_feeding"))
    assert last.state not in ("unknown", "unavailable")
    verlauf = last.attributes["verlauf"]
    assert verlauf[0]["plate"] == 2 and verlauf[0]["planned"] == 3 and verlauf[0]["source"] == "dienst"
    assert verlauf[0]["closed_by"] == "timer"
    await hass.services.async_call("button", "press", {"entity_id": entity_id(hass, "button", "sound")}, blocking=True)
    await hass.services.async_call(DOMAIN, "play_sound", {"device_id": device.id}, blocking=True)
    assert fake_cloud.calls[-2:] == [("sound", SN), ("sound", SN)]


async def _poll(hass, entry):
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


def _ago(minutes):
    return dt_util.utcnow() - timedelta(minutes=minutes)


async def test_open_from_petlibro_app_is_adopted_and_closed(hass, fake_cloud):
    entry = await setup_entry(hass)
    status_id = entity_id(hass, "sensor", "status")
    # 06:42-Fall: jemand öffnet in der App, die Feed-ID bleibt der Platzhalter.
    fake_cloud.position = 2
    fake_cloud.door_open(at=_ago(10))
    fake_cloud.ate("01m10s", at=_ago(8))
    fake_cloud.ate("50s", at=_ago(5))
    await _poll(hass, entry)
    state = hass.states.get(status_id)
    assert state.state == "offen"
    assert state.attributes["von_aussen"] is True
    assert state.attributes["grund"] == "Petlibro-App / Gerät"
    assert state.attributes["kachel"] == 2
    assert state.attributes["gefressen_s"] == 120
    assert dt_util.parse_datetime(state.attributes["geoeffnet_um"]) <= _ago(9)
    assert hass.states.get(entity_id(hass, "binary_sensor", "open_state")).state == "on"
    # In der App geschlossen
    fake_cloud.door_closed(at=_ago(1))
    await _poll(hass, entry)
    assert hass.states.get(status_id).state == "geschlossen"
    item = entry.runtime_data.feeders[SN].history[0]
    assert item["closed_by"] == "extern"
    assert item["source"] == "petlibro_app"
    assert item["plate"] == 2
    assert item["eaten_s"] == 120
    assert 8.5 < item["minutes"] < 9.5
    await _poll(hass, entry)
    assert hass.states.get(status_id).state == "geschlossen"


async def test_auto_close_after_4h(hass, fake_cloud):
    entry = await setup_entry(hass)
    fake_cloud.door_open(at=_ago(250))
    await _poll(hass, entry)
    assert entry.runtime_data.feeders[SN].is_open
    fake_cloud.door_closed(at=_ago(10), auto=True)
    await _poll(hass, entry)
    feeder = entry.runtime_data.feeders[SN]
    assert not feeder.is_open
    assert feeder.history[0]["closed_by"] == "auto_4h"


async def test_close_button_closes_app_opening(hass, fake_cloud):
    entry = await setup_entry(hass)
    fake_cloud.door_open(at=_ago(3))
    await _poll(hass, entry)
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id(hass, "button", "close")}, blocking=True
    )
    assert ("close", 666666666) in fake_cloud.calls
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "geschlossen"
    await _poll(hass, entry)
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "geschlossen"


async def test_own_open_closed_in_app(hass, fake_cloud, freezer):
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    await _poll(hass, entry)
    assert feeder.is_open and not feeder.active.get("external")
    freezer.tick(timedelta(minutes=5))
    fake_cloud.door_closed()
    await _poll(hass, entry)
    assert not feeder.is_open
    assert feeder.history[0]["closed_by"] == "extern"
    assert feeder.history[0]["planned"] == 30


async def test_own_close_is_not_readopted_while_cloud_lags(hass, fake_cloud):
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    await feeder.async_close(source="knopf")
    # Cloud hat das Schließen noch nicht protokolliert
    fake_cloud.records = [r for r in fake_cloud.records if "SUCCESS" not in r["eventType"]]
    await _poll(hass, entry)
    assert not feeder.is_open
    assert len(feeder.history) == 1


async def test_history_gets_eaten_time(hass, fake_cloud, freezer):
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    freezer.tick(timedelta(minutes=2))
    fake_cloud.ate("01m05s")
    freezer.tick(timedelta(minutes=2))
    await feeder.async_close(source="knopf")
    freezer.tick(timedelta(minutes=1))
    fake_cloud.ate("20s")  # Radar meldet erst beim Weggehen
    await _poll(hass, entry)
    assert feeder.history[0]["eaten_s"] == 85


async def test_fallback_to_feed_id_without_records(hass, fake_cloud):
    fake_cloud.work_error = True
    entry = await setup_entry(hass)
    fake_cloud.feed_id = 900
    await _poll(hass, entry)
    feeder = entry.runtime_data.feeders[SN]
    assert feeder.is_open and feeder.active["feed_id"] == 900
    fake_cloud.feed_id = None
    await _poll(hass, entry)
    assert feeder.is_open
    await _poll(hass, entry)
    assert not feeder.is_open


async def test_restore_keeps_external_open(hass, fake_cloud, hass_storage):
    fake_cloud.door_open(at=_ago(30))
    stored = {SN: {"active": {"plate": 1, "feed_id": None, "opened_at": _ago(30).isoformat(),
                              "close_at": None, "source": "petlibro_app", "external": True}}}
    await setup_entry(hass, stored=stored, hass_storage=hass_storage)
    assert not [c for c in fake_cloud.calls if c[0] == "close"]
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "offen"


async def test_eating_time_and_cloud_log(hass, fake_cloud):
    fake_cloud.grain = {"petEatingTime": 315, "todayEatingTimes": 6, "eatingTime": "05'15''"}
    entry = await setup_entry(hass)
    state = hass.states.get(entity_id(hass, "sensor", "eating_today"))
    assert state.state == "5.2"
    assert state.attributes["mahlzeiten_heute"] == 6
    feeder = entry.runtime_data.feeders[SN]
    assert feeder.cloud_log and feeder.cloud_log[0]["grain"]["petEatingTime"] == 315
    assert "events" in entry.runtime_data.coordinator.data[SN]["extra"]["errors"]


LB = "LB0001"


def litter_id(hass, platform, key):
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{LB}_{key}")


async def test_litter_box_entities_and_problem(hass, fake_cloud):
    events = []
    hass.bus.async_listen("petlibro_pilot_litter", lambda e: events.append(e.data))
    entry = await setup_entry(hass)
    assert hass.states.get(litter_id(hass, "sensor", "litter_status")).state == "bereit"
    assert hass.states.get(litter_id(hass, "binary_sensor", "litter_problem")).state == "off"
    assert hass.states.get(litter_id(hass, "sensor", "litter_level")).state == "60"
    assert hass.states.get(litter_id(hass, "sensor", "litter_filter_days")).state == "2"
    assert hass.states.get(litter_id(hass, "switch", "litter_deodorization")).state == "on"
    assert hass.states.get(litter_id(hass, "switch", "litter_auto_clean")).state == "on"
    # Abfalleimer voll → angehalten, Problem + Benachrichtigung + Ereignis
    fake_cloud.litter_real.update(rubbishFullState=True, deviceStoppedWorking=True)
    fake_cloud.litter_data["exceptionMessage"] = "Abfalleimer voll"
    await _poll(hass, entry)
    state = hass.states.get(litter_id(hass, "sensor", "litter_status"))
    assert state.state == "angehalten"
    assert state.attributes["meldung"] == "Abfalleimer voll"
    assert hass.states.get(litter_id(hass, "binary_sensor", "litter_bin_full")).state == "on"
    assert hass.states.get(litter_id(hass, "binary_sensor", "litter_problem")).state == "on"
    assert events[-1]["action"] == "problem"
    # geleert
    fake_cloud.litter_real.update(rubbishFullState=False, deviceStoppedWorking=False)
    fake_cloud.litter_data["exceptionMessage"] = ""
    await _poll(hass, entry)
    assert hass.states.get(litter_id(hass, "sensor", "litter_status")).state == "bereit"
    assert events[-1]["action"] == "ok"


async def test_litter_commands_and_switches(hass, fake_cloud):
    await setup_entry(hass)
    await hass.services.async_call(
        "button", "press", {"entity_id": litter_id(hass, "button", "litter_clean")}, blocking=True
    )
    await hass.async_block_till_done()
    assert ("cmd", "CLEAN") in fake_cloud.calls
    assert hass.states.get(litter_id(hass, "sensor", "litter_status")).state == "arbeitet"
    for key, action in (("litter_empty", "EMPTY"), ("litter_leveling", "LEVELING"),
                        ("litter_stop", "STOP"), ("litter_vacuum", "VACUUM")):
        await hass.services.async_call(
            "button", "press", {"entity_id": litter_id(hass, "button", key)}, blocking=True
        )
        assert ("cmd", action) in fake_cloud.calls
    await hass.services.async_call(
        "button", "press", {"entity_id": litter_id(hass, "button", "litter_reset_filter")},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(litter_id(hass, "sensor", "litter_filter_days")).state == "90"
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": litter_id(hass, "switch", "litter_deodorization")},
        blocking=True,
    )
    assert ("deo", "SMART", False) in fake_cloud.calls
    assert hass.states.get(litter_id(hass, "switch", "litter_deodorization")).state == "off"
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": litter_id(hass, "switch", "litter_auto_clean")},
        blocking=True,
    )
    assert ("clean_mode", "MANUAL", 60) in fake_cloud.calls


async def test_litter_visits_and_websocket(hass, fake_cloud, hass_ws_client):
    events = []
    hass.bus.async_listen("petlibro_pilot_litter", lambda e: events.append(e.data))
    now = dt_util.utcnow()

    def rec(event, minutes, params="{}", content="", kind="DETECTION_EVENT"):
        return {"type": kind, "eventType": event, "params": params, "content": content,
                "recordTime": int((now - timedelta(minutes=minutes)).timestamp() * 1000)}

    fake_cloud.litter_records = [
        rec("PET_TOILET_EVENT", 30, '{"seconds":"01m20s","weight":"4.8"}', "Katze war 1:20 auf dem Klo"),
        rec("AUTO_CLEAN_SUCCESS_EVENT", 25, content="Reinigung abgeschlossen", kind="CLEAN_EVENT"),
    ]
    entry = await setup_entry(hass)
    assert hass.states.get(litter_id(hass, "sensor", "litter_visits_today")).state in ("0", "1")
    last = hass.states.get(litter_id(hass, "sensor", "litter_last_visit"))
    assert last.attributes["sekunden"] == 80
    assert last.attributes["gewicht"] == 4.8
    assert hass.states.get(litter_id(hass, "sensor", "litter_last_clean")).state != "unknown"
    fake_cloud.litter_records.append(
        rec("PET_POTTY_RECORD_EVENT", 1,
            '{"petName":"Yoshii","seconds":"45s","deviceName":"Luma"}', "neu", kind="POTTY_RECORD")
    )
    await _poll(hass, entry)
    assert events[-1]["action"] == "visit" and events[-1]["sekunden"] == 45
    assert events[-1]["katze"] == "Yoshii"
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "petlibro_pilot/litter_boxes"})
    msg = await client.receive_json()
    box = msg["result"][0]
    assert box["entities"]["litter_clean"].startswith("button.")
    assert box["timeline"][0]["text"] == "neu"
    assert box["maintenance"]["filter"] == [2, 90]



async def test_litter_empty_blocked_when_bin_full(hass, fake_cloud):
    fake_cloud.litter_real["rubbishFullState"] = True
    await setup_entry(hass)
    entity = litter_id(hass, "button", "litter_empty")
    assert er.async_get(hass).async_get(entity).entity_category == "config"
    with pytest.raises(HomeAssistantError, match="abgelehnt"):
        await hass.services.async_call("button", "press", {"entity_id": entity}, blocking=True)
    assert ("cmd", "EMPTY") not in fake_cloud.calls


async def test_tray_eaten_since_refill(hass, fake_cloud, freezer):
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    freezer.tick(timedelta(minutes=2))
    fake_cloud.ate("01m05s")
    freezer.tick(timedelta(minutes=1))
    await feeder.async_rotate_to(2)  # bei offenem Deckel weiter
    freezer.tick(timedelta(minutes=2))
    fake_cloud.ate("30s")
    await _poll(hass, entry)
    # läuft noch: live zugeordnet
    assert feeder.tray_eaten_seconds(1) == 65
    assert feeder.tray_eaten_seconds(2) == 30
    freezer.tick(timedelta(minutes=1))
    await feeder.async_close(source="knopf")
    await _poll(hass, entry)
    assert feeder.history[0]["eaten_by_plate"] == {"1": 65, "2": 30}
    assert hass.states.get(entity_id(hass, "sensor", "tray_1_eaten")).state == "1.1"
    # Schale 1 neu befüllt → zählt wieder ab 0, Schale 2 unverändert
    freezer.tick(timedelta(minutes=1))
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id(hass, "button", "refill_1")}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "sensor", "tray_1_eaten")).state == "0.0"
    assert hass.states.get(entity_id(hass, "sensor", "tray_2_eaten")).state == "0.5"
    assert hass.states.get(entity_id(hass, "sensor", "tray_1_eaten")).attributes["befuellt_um"]
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id(hass, "button", "refill_all")}, blocking=True
    )
    assert feeder.tray_eaten_seconds(2) == 0


async def test_open_timeout_but_device_opened(hass, fake_cloud):
    """11.12.2026: manualFeedNow lief in eine Zeitüberschreitung, das Gerät öffnete trotzdem."""
    fake_cloud.open_timeout = True
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="zeitplan:Frühstück")
    assert feeder.is_open and not feeder.active.get("external")
    assert feeder.last_error is None
    assert hass.states.get(entity_id(hass, "sensor", "status")).state == "offen"


async def test_close_sends_stop_even_without_feed_id(hass, fake_cloud):
    """11.12.2026: Cloud meldete manualFeedId None, Schließen wurde nie gesendet."""
    fake_cloud.plan_none = True
    entry = await setup_entry(hass)
    fake_cloud.door_open(at=_ago(5))
    await _poll(hass, entry)
    feeder = entry.runtime_data.feeders[SN]
    assert feeder.is_open
    await feeder.async_close(source="knopf")
    assert ("close", 666666666) in fake_cloud.calls
    await _poll(hass, entry)
    assert not feeder.is_open


async def test_unconfirmed_close_retries_then_shows_open(hass, fake_cloud, freezer):
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    fake_cloud.stop_ignored = True
    await feeder.async_close(source="knopf")
    await _poll(hass, entry)
    assert not feeder.is_open  # noch innerhalb der Wartezeit
    freezer.tick(timedelta(minutes=4))
    await _poll(hass, entry)
    await hass.async_block_till_done()
    closes = [c for c in fake_cloud.calls if c[0] == "close"]
    assert len(closes) == 2  # einmal nachgeschlossen
    freezer.tick(timedelta(minutes=4))
    await _poll(hass, entry)
    state = hass.states.get(entity_id(hass, "sensor", "status"))
    assert state.state == "offen"
    assert state.attributes["grund"].startswith("Schließen nicht bestätigt")
    assert "nicht zugegangen" in state.attributes["letzter_fehler"]


async def test_timer_close_waits_while_pet_eats(hass, fake_cloud, freezer):
    """13./15.12.2026: Timer schloss, während die Katze fraß → 2043. Jetzt wird gewartet."""
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 10, source="knopf")
    freezer.tick(timedelta(minutes=10, seconds=1))
    fake_cloud.ate("40s", at=dt_util.utcnow() - timedelta(seconds=20))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert fake_cloud.stop_tries == 0
    assert feeder.is_open
    state = hass.states.get(entity_id(hass, "sensor", "status"))
    assert state.attributes["hinweis"].startswith("Katze frisst")
    # Eine Minute später ist der letzte Besuch 80 s her → noch warten
    freezer.tick(timedelta(minutes=1, seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert fake_cloud.stop_tries == 0
    # Danach ruhig → schließen
    freezer.tick(timedelta(minutes=1, seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert fake_cloud.calls[-1] == ("close", 500)
    assert not feeder.is_open
    assert feeder.close_note is None


async def test_timer_close_pet_wait_is_limited(hass, fake_cloud, freezer):
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 10, source="knopf")
    freezer.tick(timedelta(minutes=10, seconds=1))
    for _ in range(12):
        fake_cloud.ate("30s", at=dt_util.utcnow() - timedelta(seconds=5))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        if not feeder.is_open:
            break
        freezer.tick(timedelta(minutes=1, seconds=1))
    assert not feeder.is_open  # nach höchstens 10 min Warten trotzdem zu
    assert fake_cloud.calls[-1] == ("close", 500)


async def test_knopf_close_does_not_wait_for_pet(hass, fake_cloud):
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    fake_cloud.ate("40s")
    await feeder.async_close(source="knopf")
    assert not feeder.is_open


async def test_blocked_lid_retries_every_minute(hass, fake_cloud, freezer):
    """2043: nicht sofort nachschieben, sondern in 1 min erneut – ohne Dauerbenachrichtigung."""
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    fake_cloud.stop_blocked = 2
    events = []
    hass.bus.async_listen(f"{DOMAIN}_feed", lambda e: events.append(e.data["action"]))
    with pytest.raises(HomeAssistantError, match="blockiert"):
        await feeder.async_close(source="knopf")
    assert fake_cloud.stop_tries == 1  # kein sofortiges Nachschieben
    state = hass.states.get(entity_id(hass, "sensor", "status"))
    assert state.state == "offen"
    assert "blockiert" in state.attributes["letzter_fehler"]
    freezer.tick(timedelta(minutes=1, seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert fake_cloud.stop_tries == 2 and feeder.is_open
    freezer.tick(timedelta(minutes=1, seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert not feeder.is_open
    assert feeder.last_error is None
    assert events == ["blocked", "blocked", "closed"]


async def test_close_failures_back_off(hass, fake_cloud, freezer):
    """15.12.2026: alle 9 min neun Anfragen über Stunden – jetzt wachsende Abstände."""
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    fake_cloud.fail_stop = 99
    with pytest.raises(HomeAssistantError):
        await feeder.async_close(source="knopf")
    assert fake_cloud.stop_tries == 3
    assert "Neuer Versuch in 5 min" in feeder.last_error
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert fake_cloud.stop_tries == 6
    assert "Neuer Versuch in 10 min" in feeder.last_error
    assert "Strom" in feeder.last_error
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert fake_cloud.stop_tries == 6  # erst nach 10 min wieder
    fake_cloud.fail_stop = 0
    freezer.tick(timedelta(minutes=4, seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert not feeder.is_open
    assert feeder.last_error is None


async def test_open_works_while_close_hangs(hass, fake_cloud):
    """15.12.2026: Gerät hing nach 2043, HA zeigte „offen“; erst neues Öffnen half."""
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    fake_cloud.fail_stop = 99
    with pytest.raises(HomeAssistantError):
        await feeder.async_close(source="knopf")
    tries = fake_cloud.stop_tries
    await feeder.async_open(2, 30, source="knopf")
    assert fake_cloud.stop_tries == tries  # kein weiterer Schließversuch vorher
    assert fake_cloud.calls[-1] == ("open", 2)
    assert feeder.is_open and feeder.active["plate"] == 2
    assert feeder.last_error is None
    assert feeder.history[0]["closed_by"] == "neu_geoeffnet"


async def test_open_continues_when_pre_close_fails(hass, fake_cloud):
    entry = await setup_entry(hass)
    feeder = entry.runtime_data.feeders[SN]
    await feeder.async_open(1, 30, source="knopf")
    fake_cloud.fail_stop = 3
    await feeder.async_open(3, 30, source="knopf")
    assert fake_cloud.stop_tries == 3
    assert fake_cloud.calls[-1] == ("open", 3)
    assert feeder.is_open and feeder.active["plate"] == 3
    assert feeder.last_error is None
