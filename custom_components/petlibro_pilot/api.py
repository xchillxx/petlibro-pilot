"""Schlanker Client für die Petlibro-Cloud (nur was der Wet Feeder braucht)."""

from __future__ import annotations

import asyncio
from hashlib import md5
import logging
import uuid
from typing import Any

import aiohttp

from .const import (
    API_BASE_URL,
    APP_ID,
    APP_SN,
    APP_VERSION,
    COMMAND_TIMEOUT_SECONDS,
    LOGIN_COUNTRY,
)

_LOGGER = logging.getLogger(__name__)

CODE_OK = 0
CODE_NOT_LOGGED_IN = 1009
CODE_ILLEGAL_PASSWORD = 1102
CODE_ACCOUNT_NOT_FOUND = 1103
# „电机异常无法关门“ – Motor kann den Deckel nicht schließen (Katze am Napf, Einklemmschutz)
CODE_LID_BLOCKED = 2043


class PetlibroError(Exception):
    """Allgemeiner Fehler der Petlibro-Cloud."""


class PetlibroAuthError(PetlibroError):
    """Login abgelehnt (E-Mail/Passwort falsch)."""


class PetlibroLidBlocked(PetlibroError):
    """Das Gerät konnte den Deckel nicht bewegen (Code 2043, meist Katze im Weg)."""


def hash_password(password: str) -> str:
    """Die App schickt das Passwort als MD5-Hash."""
    return md5(password.encode("utf-8")).hexdigest()  # noqa: S324 - vom Anbieter vorgegeben


def _extract_list(data: Any) -> list[dict]:
    """Geräteliste ist normalerweise eine Liste; zur Sicherheit auch {list|records|devices: [...]}."""
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        for key in ("list", "records", "devices", "deviceList", "data"):
            if isinstance(data.get(key), list):
                return [d for d in data[key] if isinstance(d, dict)]
    return []


class PetlibroApi:
    """Zugriff auf api.us.petlibro.com (gilt auch für EU-Konten)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        password: str,
        time_zone: str,
        token: str | None = None,
        base_url: str = API_BASE_URL,
        country: str = LOGIN_COUNTRY,
    ) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._time_zone = time_zone
        self._base_url = base_url.rstrip("/")
        self.country = country
        self.token = token
        self._login_lock = asyncio.Lock()
        self.on_token_change: Any = None  # Callback(token) zum Speichern

    @property
    def _headers(self) -> dict[str, str]:
        headers = {
            "source": "ANDROID",
            "language": "DE",
            "timezone": self._time_zone,
            "version": APP_VERSION,
            "Content-Type": "application/json",
        }
        if self.token:
            headers["token"] = self.token
        return headers

    async def login(self) -> str:
        """Meldet sich an und liefert den Token."""
        async with self._login_lock:
            payload = {
                "appId": APP_ID,
                "appSn": APP_SN,
                "country": self.country,
                "email": self._email,
                "password": hash_password(self._password),
                "phoneBrand": "",
                "phoneSystemVersion": "",
                "timezone": self._time_zone,
                "thirdId": None,
                "type": None,
            }
            data = await self._raw("/member/auth/login", payload, with_token=False)
            code = data.get("code")
            if code in (CODE_ILLEGAL_PASSWORD, CODE_ACCOUNT_NOT_FOUND):
                raise PetlibroAuthError(f"Login abgelehnt ({code}: {data.get('msg')})")
            if code != CODE_OK:
                raise PetlibroError(f"Login fehlgeschlagen ({code}: {data.get('msg')})")
            token = (data.get("data") or {}).get("token")
            if not isinstance(token, str) or not token:
                raise PetlibroError("Login ohne Token")
            self.token = token
            if self.on_token_change:
                self.on_token_change(token)
            return token

    async def _raw(
        self,
        path: str,
        payload: dict,
        with_token: bool = True,
        attempts: int = 3,
        timeout: float = 20,
    ) -> dict:
        headers = self._headers
        if not with_token:
            headers.pop("token", None)
        url = f"{self._base_url}{path}"
        last_err: Exception | None = None
        for attempt in range(attempts):
            try:
                async with self._session.post(
                    url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout)
                ) as resp:
                    if resp.status >= 500:
                        last_err = PetlibroError(f"{path}: HTTP {resp.status}")
                        await asyncio.sleep(2 * (attempt + 1))
                        continue
                    if resp.status != 200:
                        raise PetlibroError(f"{path}: HTTP {resp.status}")
                    data = await resp.json(content_type=None)
                    if not isinstance(data, dict):
                        raise PetlibroError(f"{path}: unerwartete Antwort")
                    return data
            except (TimeoutError, aiohttp.ClientError) as err:
                last_err = err
                await asyncio.sleep(2 * (attempt + 1))
        raise PetlibroError(f"{path}: {type(last_err).__name__} {last_err}".strip())

    async def request(
        self,
        path: str,
        payload: dict | None = None,
        retry: bool = True,
        timeout: float = 20,
    ) -> Any:
        """POST mit automatischem Neu-Login bei abgelaufenem Token.

        retry=False: bei Zeitüberschreitung nicht wiederholen (Befehle, die das Gerät
        sonst doppelt ausführen könnte, z. B. Drehen oder Öffnen).
        """
        payload = payload or {}
        attempts = 3 if retry else 1
        if not self.token:
            await self.login()
        data = await self._raw(path, payload, attempts=attempts, timeout=timeout)
        if data.get("code") == CODE_NOT_LOGGED_IN:
            _LOGGER.debug("Token abgelaufen, melde neu an")
            await self.login()
            data = await self._raw(path, payload, attempts=attempts, timeout=timeout)
        if data.get("code") == CODE_LID_BLOCKED:
            raise PetlibroLidBlocked(f"{path}: {data.get('code')} Deckel blockiert ({data.get('msg')})")
        if data.get("code") != CODE_OK:
            raise PetlibroError(f"{path}: {data.get('code')} {data.get('msg')}")
        return data.get("data")

    # --- Geräte -----------------------------------------------------------

    async def list_devices(self) -> list[dict]:
        data = await self.request("/device/device/list", {})
        devices = _extract_list(data)
        _LOGGER.debug(
            "Geräteliste (%s): %s",
            type(data).__name__,
            [(d.get("productName"), d.get("productIdentifier"), d.get("deviceShareState")) for d in devices],
        )
        return devices

    async def real_info(self, serial: str) -> dict:
        data = await self.request("/device/device/realInfo", {"id": serial, "deviceSn": serial})
        return data if isinstance(data, dict) else {}

    async def wet_plan(self, serial: str) -> dict:
        data = await self.request(
            "/device/wetFeedingPlan/wetListV3", {"id": serial, "deviceSn": serial}
        )
        return data if isinstance(data, dict) else {}

    async def grain_status(self, serial: str) -> Any:
        """Tagesstatistik (bei anderen Feedern u. a. Fresszeit `petEatingTime`)."""
        return await self.request("/device/data/grainStatus", {"id": serial, "deviceSn": serial})

    async def work_records(self, serial: str, start_ms: int, end_ms: int, size: int = 100) -> Any:
        """Arbeitsprotokoll des Geräts (Öffnen, Schließen, Fressen …)."""
        return await self.request(
            "/device/workRecord/list",
            {"deviceSn": serial, "startTime": start_ms, "endTime": end_ms, "size": size},
        )

    async def device_events(self, serial: str) -> Any:
        return await self.request("/data/event/deviceEventsV2", {"id": serial})

    # --- Katzenklo --------------------------------------------------------

    async def data_real_info(self, serial: str) -> dict:
        data = await self.request("/data/data/realInfo", {"id": serial, "deviceSn": serial})
        return data if isinstance(data, dict) else {}

    async def attribute_settings(self, serial: str) -> dict:
        data = await self.request(
            "/device/setting/getAttributeSetting", {"id": serial, "deviceSn": serial}
        )
        return data if isinstance(data, dict) else {}

    async def exec_command(self, serial: str, action: str) -> Any:
        """CLEAN, EMPTY, LEVELING, STOP, VACUUM … (wie die App)."""
        return await self.request(
            "/device/device/execCmdService",
            {"deviceSn": serial, "action": action, "requestId": uuid.uuid4().hex},
        )

    async def cleaning_reset(self, serial: str) -> Any:
        return await self.request(
            "/device/device/machineCleaningReset",
            {"deviceSn": serial, "requestId": uuid.uuid4().hex, "timeout": 5000},
        )

    async def filter_reset(self, serial: str) -> Any:
        return await self.request(
            "/device/device/filterReset",
            {"deviceSn": serial, "requestId": uuid.uuid4().hex, "timeout": 5000},
        )

    async def set_deodorization(self, serial: str, mode: str, on: bool) -> Any:
        return await self.request(
            "/device/setting/updateDeodorizationSetting",
            {"deviceSn": serial, "deodorizationMode": mode, "deodorizationModeSwitch": on},
        )

    async def set_clean_mode(self, serial: str, mode: str, delay_sec: int) -> Any:
        return await self.request(
            "/device/setting/updateCleanModeSetting",
            {"deviceSn": serial, "cleanMode": mode, "autoDelaySec": delay_sec},
        )

    # --- Wet Feeder -------------------------------------------------------

    async def manual_feed_now(self, serial: str, plate: int) -> Any:
        """Öffnet den Deckel über der Kachel, die gerade vorne steht."""
        return await self.request(
            "/device/wetFeedingPlan/manualFeedNow",
            {"deviceSn": serial, "plate": plate},
            retry=False,
            timeout=COMMAND_TIMEOUT_SECONDS,
        )

    async def stop_feed_now(self, serial: str, feed_id: int) -> Any:
        """Schließt den Deckel einer manuellen Fütterung.

        Die Cloud antwortet erst, wenn das Gerät fertig ist (13.12.2026: Antwort kam erst,
        als die Katze weg war). Darum lange warten und nicht selbst nachschieben – sonst
        stapeln sich Befehle, die das Gerät später nacheinander abarbeitet.
        """
        return await self.request(
            "/device/wetFeedingPlan/stopFeedNow",
            {"deviceSn": serial, "feedId": feed_id},
            retry=False,
            timeout=COMMAND_TIMEOUT_SECONDS,
        )

    async def rotate_one(self, serial: str) -> Any:
        """Dreht den Teller um eine Kachel weiter (Kachelnummer im Befehl ist egal)."""
        return await self.request(
            "/device/wetFeedingPlan/platePositionChange", {"deviceSn": serial, "plate": 1}, retry=False
        )

    async def feed_audio(self, serial: str) -> Any:
        return await self.request("/device/wetFeedingPlan/feedAudio", {"deviceSn": serial})
