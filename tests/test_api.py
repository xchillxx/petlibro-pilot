"""API-Client gegen gemockte HTTP-Antworten."""

import pytest

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.petlibro_pilot.api import (
    PetlibroApi,
    PetlibroAuthError,
    PetlibroError,
    PetlibroLidBlocked,
    hash_password,
)

BASE = "https://api.us.petlibro.com"


async def test_login_hashes_password_and_stores_token(hass, aioclient_mock):
    aioclient_mock.post(f"{BASE}/member/auth/login", json={"code": 0, "data": {"token": "T1"}})
    saved = []
    api = PetlibroApi(async_get_clientsession(hass), "a@b.de", "pw", "Europe/Berlin")
    api.on_token_change = saved.append
    assert await api.login() == "T1"
    body = aioclient_mock.mock_calls[0][2]
    assert body["password"] == hash_password("pw") == "8fe4c11451281c094a6578e6ddbf5eed"
    assert body["timezone"] == "Europe/Berlin"
    assert saved == ["T1"]


async def test_wrong_password(hass, aioclient_mock):
    aioclient_mock.post(f"{BASE}/member/auth/login", json={"code": 1102, "msg": "ILLEGAL_PASSWORD"})
    api = PetlibroApi(async_get_clientsession(hass), "a@b.de", "pw", "Europe/Berlin")
    with pytest.raises(PetlibroAuthError):
        await api.login()


async def test_relogin_on_expired_token(hass, aioclient_mock):
    aioclient_mock.post(f"{BASE}/member/auth/login", json={"code": 0, "data": {"token": "NEU"}})
    calls = {"n": 0}

    async def device_list(method, url, data):
        from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse
        calls["n"] += 1
        if calls["n"] == 1:
            return AiohttpClientMockResponse(method, url, json={"code": 1009, "msg": "NOT_YET_LOGIN"})
        return AiohttpClientMockResponse(method, url, json={"code": 0, "data": [{"deviceSn": "X"}]})

    aioclient_mock.post(f"{BASE}/device/device/list", side_effect=device_list)
    api = PetlibroApi(async_get_clientsession(hass), "a@b.de", "pw", "Europe/Berlin", token="ALT")
    assert await api.list_devices() == [{"deviceSn": "X"}]
    assert api.token == "NEU"


async def test_error_code_raises(hass, aioclient_mock):
    aioclient_mock.post(
        f"{BASE}/device/wetFeedingPlan/manualFeedNow", json={"code": 2001, "msg": "offline"}
    )
    api = PetlibroApi(async_get_clientsession(hass), "a@b.de", "pw", "Europe/Berlin", token="T")
    with pytest.raises(PetlibroError):
        await api.manual_feed_now("SN", 2)
    assert aioclient_mock.mock_calls[0][2] == {"deviceSn": "SN", "plate": 2}


async def test_device_list_wrapped_in_dict(hass, aioclient_mock):
    aioclient_mock.post(
        f"{BASE}/device/device/list",
        json={"code": 0, "data": {"list": [{"deviceSn": "A", "productName": "Polar Wet Food Feeder"}]}},
    )
    api = PetlibroApi(async_get_clientsession(hass), "a@b.de", "pw", "Europe/Berlin", token="T")
    assert [d["deviceSn"] for d in await api.list_devices()] == ["A"]


async def test_login_sends_country(hass, aioclient_mock):
    aioclient_mock.post(f"{BASE}/member/auth/login", json={"code": 0, "data": {"token": "T"}})
    api = PetlibroApi(
        async_get_clientsession(hass), "a@b.de", "pw", "Europe/Berlin", country="DE"
    )
    await api.login()
    assert aioclient_mock.mock_calls[0][2]["country"] == "DE"


async def test_lid_blocked_code_2043(hass, aioclient_mock):
    """15.12.2026: „电机异常无法关门“ beim Schließen, während die Katze fraß."""
    aioclient_mock.post(
        f"{BASE}/device/wetFeedingPlan/stopFeedNow",
        json={"code": 2043, "msg": "电机异常无法关门"},
    )
    api = PetlibroApi(async_get_clientsession(hass), "a@b.de", "pw", "Europe/Berlin", token="T")
    with pytest.raises(PetlibroLidBlocked):
        await api.stop_feed_now("SN", 666666666)
    assert len(aioclient_mock.mock_calls) == 1  # kein automatisches Nachschieben
