"""Simulierte Petlibro-Cloud für Tests."""

import json


class FakeCloud:
    def __init__(self):
        self.position = 1
        self.feed_id = None
        self.next_feed_id = 500
        self.calls = []
        self.fail_stop = 0
        self.only_country = None  # Geräte nur bei diesem Login-Land
        self.logins = []
        self.login_errors = {}  # Land -> Fehlermeldung
        self.password = "geheim"
        self.plan_entries = []
        self.grain = {}
        self.running = "IDLE"
        self.records = []  # Arbeitsprotokoll, beliebige Reihenfolge
        self.work_error = False
        self.plan_none = False  # Cloud liefert manualFeedId None statt Platzhalter
        self.open_timeout = False  # manualFeedNow läuft in Zeitüberschreitung, Gerät öffnet trotzdem
        self.stop_ignored = False  # stopFeedNow ohne Fehler, Deckel bleibt aber offen
        self.stop_tries = 0
        self.stop_blocked = 0  # so oft meldet stopFeedNow 2043 (Deckel blockiert, Katze im Weg)
        self.devices = [
            {"deviceSn": "AF0001", "productName": "Polar Wet Food Feeder",
             "productIdentifier": "PLAF109", "name": "Katzen-Bar", "online": True,
             "softwareVersion": "2.0.35"},
            {"deviceSn": "WF0002", "productName": "Dockstream Smart Fountain",
             "productIdentifier": "PLWF105", "name": "Brunnen"},
            {"deviceSn": "LB0001", "productName": "Luma Smart Litter Box",
             "productIdentifier": "PLLB001", "name": "Klo", "online": True,
             "softwareVersion": "1.0.21"},
        ]
        self.litter_real = {"online": True, "runningState": "IDLE", "deviceStoppedWorking": False,
                            "rubbishFullState": False, "rubbishInplaceState": True,
                            "weightPercent": 60, "remainingCleaningDays": 42,
                            "machineCleaningFrequency": 60, "remainingReplacementDays": 2,
                            "filterReplacementFrequency": 90}
        self.litter_data = {"exceptionMessage": "", "doorState": "CLOSE", "remainingMatDays": 42,
                            "actDeodorizationMode": "SMART"}
        self.litter_settings = {"cleanMode": "AUTO", "autoDelaySec": 60,
                                "deodorizationModeSwitch": True, "deodorizationMode": "SMART"}
        self.litter_records = []

    def record(self, event_type, kind="WET_GRAIN_EVENT", at=None, params="{}"):
        from homeassistant.util import dt as dt_util
        at = at or dt_util.utcnow()
        self.records.append({"type": kind, "eventType": event_type,
                             "recordTime": int(at.timestamp() * 1000), "params": params})

    def door_open(self, at=None):
        self.record("DEVICE_MANUAL_GRAIN_OPEN_DOOR_EVENT", at=at)

    def door_closed(self, at=None, auto=False):
        if auto:
            self.record("MANUAL_FEEDING_AUTO_SUCCESS", at=at)
        else:
            self.record("MANUAL_FEEDING_SUCCESS", kind="GRAIN_OUTPUT_SUCCESS", at=at)

    def ate(self, seconds_text, at=None):
        self.record("PET_DETECT_LEAVE_EVENT", kind="DETECTION_EVENT", at=at,
                    params=json.dumps({"seconds": seconds_text}))


CLOUD = FakeCloud()


class FakeApi:
    def __init__(self, session, email, password, time_zone, token=None, base_url=None, country="US"):
        self.country = country
        self.token = token
        self.email = email
        self.password = password
        self.on_token_change = None

    async def login(self):
        from custom_components.petlibro_pilot.api import PetlibroAuthError
        if self.password != CLOUD.password:
            raise PetlibroAuthError("falsch")
        CLOUD.logins.append(self.country)
        if self.country in CLOUD.login_errors:
            from custom_components.petlibro_pilot.api import PetlibroError
            raise PetlibroError(CLOUD.login_errors[self.country])
        self.token = "tok"
        return "tok"

    async def list_devices(self):
        if CLOUD.only_country and self.country != CLOUD.only_country:
            return []
        return CLOUD.devices

    async def real_info(self, serial):
        if serial == "LB0001":
            return dict(CLOUD.litter_real)
        return {"platePosition": CLOUD.position, "online": True, "electricQuantity": 80,
                "barnDoorError": False, "wifiRssi": -55, "runningState": CLOUD.running,
                "timezone": "Europe/Berlin"}

    async def wet_plan(self, serial):
        # Wie die echte Cloud: Platzhalter 666666666, wenn nichts offen ist.
        return {"templateName": None,
                "manualFeedId": CLOUD.feed_id if CLOUD.feed_id is not None
                else (None if CLOUD.plan_none else 666666666),
                "plan": CLOUD.plan_entries}

    async def grain_status(self, serial):
        return CLOUD.grain

    async def work_records(self, serial, start_ms, end_ms, size=100):
        from custom_components.petlibro_pilot.api import PetlibroError
        if CLOUD.work_error:
            raise PetlibroError("kaputt")
        records = CLOUD.litter_records if serial == "LB0001" else CLOUD.records
        return [{"recordTime": "2026/12/01", "workRecords": list(records)}]

    async def data_real_info(self, serial):
        return dict(CLOUD.litter_data)

    async def attribute_settings(self, serial):
        return dict(CLOUD.litter_settings)

    async def exec_command(self, serial, action):
        CLOUD.calls.append(("cmd", action))
        if action == "CLEAN":
            CLOUD.litter_real["runningState"] = "CLEANING"

    async def cleaning_reset(self, serial):
        CLOUD.calls.append(("reset", "cleaning"))
        CLOUD.litter_real["remainingCleaningDays"] = 60

    async def filter_reset(self, serial):
        CLOUD.calls.append(("reset", "filter"))
        CLOUD.litter_real["remainingReplacementDays"] = 90

    async def set_deodorization(self, serial, mode, on):
        CLOUD.calls.append(("deo", mode, on))
        CLOUD.litter_settings["deodorizationModeSwitch"] = on

    async def set_clean_mode(self, serial, mode, delay):
        CLOUD.calls.append(("clean_mode", mode, delay))
        CLOUD.litter_settings["cleanMode"] = mode

    async def device_events(self, serial):
        from custom_components.petlibro_pilot.api import PetlibroError
        raise PetlibroError("nicht unterstützt")

    async def manual_feed_now(self, serial, plate):
        CLOUD.calls.append(("open", CLOUD.position))
        CLOUD.door_open()
        if CLOUD.open_timeout:
            from custom_components.petlibro_pilot.api import PetlibroError
            raise PetlibroError("/device/wetFeedingPlan/manualFeedNow: TimeoutError")
        CLOUD.feed_id = CLOUD.next_feed_id
        CLOUD.next_feed_id += 1
        return None

    async def stop_feed_now(self, serial, feed_id):
        from custom_components.petlibro_pilot.api import PetlibroError
        CLOUD.stop_tries += 1
        if CLOUD.stop_blocked > 0:
            from custom_components.petlibro_pilot.api import PetlibroLidBlocked
            CLOUD.stop_blocked -= 1
            raise PetlibroLidBlocked("/device/wetFeedingPlan/stopFeedNow: 2043 Deckel blockiert")
        if CLOUD.fail_stop > 0:
            CLOUD.fail_stop -= 1
            raise PetlibroError("kaputt")
        # Wie die echte Cloud: ohne laufende ID schließt auch der Platzhalter.
        assert feed_id == (CLOUD.feed_id if CLOUD.feed_id is not None else 666666666)
        CLOUD.calls.append(("close", feed_id))
        CLOUD.feed_id = None
        if not CLOUD.stop_ignored:
            CLOUD.door_closed()

    async def rotate_one(self, serial):
        CLOUD.calls.append(("rotate", CLOUD.position))
        CLOUD.position = CLOUD.position % 3 + 1

    async def feed_audio(self, serial):
        CLOUD.calls.append(("sound", serial))
        return None
