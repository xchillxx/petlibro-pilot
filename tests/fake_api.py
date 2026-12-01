"""Simulierte Petlibro-Cloud für Tests."""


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
        self.devices = [
            {"deviceSn": "AF0001", "productName": "Polar Wet Food Feeder",
             "productIdentifier": "PLAF109", "name": "Katzen-Bar", "online": True,
             "softwareVersion": "2.0.35"},
            {"deviceSn": "WF0002", "productName": "Dockstream Smart Fountain",
             "productIdentifier": "PLWF105", "name": "Brunnen"},
        ]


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
        return {"platePosition": CLOUD.position, "online": True, "electricQuantity": 80,
                "barnDoorError": False, "wifiRssi": -55, "runningState": CLOUD.running,
                "timezone": "Europe/Berlin"}

    async def wet_plan(self, serial):
        # Wie die echte Cloud: Platzhalter 666666666, wenn nichts offen ist.
        return {"templateName": None,
                "manualFeedId": CLOUD.feed_id if CLOUD.feed_id is not None else 666666666,
                "plan": CLOUD.plan_entries}

    async def grain_status(self, serial):
        return CLOUD.grain

    async def work_records(self, serial, start_ms, end_ms, size=50):
        return []

    async def device_events(self, serial):
        from custom_components.petlibro_pilot.api import PetlibroError
        raise PetlibroError("nicht unterstützt")

    async def manual_feed_now(self, serial, plate):
        CLOUD.calls.append(("open", CLOUD.position))
        CLOUD.feed_id = CLOUD.next_feed_id
        CLOUD.next_feed_id += 1
        return None

    async def stop_feed_now(self, serial, feed_id):
        from custom_components.petlibro_pilot.api import PetlibroError
        if CLOUD.fail_stop > 0:
            CLOUD.fail_stop -= 1
            raise PetlibroError("kaputt")
        assert feed_id == CLOUD.feed_id
        CLOUD.calls.append(("close", feed_id))
        CLOUD.feed_id = None

    async def rotate_one(self, serial):
        CLOUD.calls.append(("rotate", CLOUD.position))
        CLOUD.position = CLOUD.position % 3 + 1

    async def feed_audio(self, serial):
        CLOUD.calls.append(("sound", serial))
        return None
