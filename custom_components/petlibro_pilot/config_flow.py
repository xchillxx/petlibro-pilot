"""Einrichtung (Petlibro-Konto) und Optionen (Zeitpläne anlegen/ändern/löschen)."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
import uuid

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)

from .api import PetlibroApi, PetlibroAuthError, PetlibroError
from .const import (
    CONF_COUNTRY,
    CONF_SCHEDULES,
    CONF_TOKEN,
    DEFAULT_DURATION_MIN,
    DOMAIN,
    LOGIN_COUNTRY,
    MAX_DURATION_MIN,
    MIN_DURATION_MIN,
    PASSWORD_MAX_LENGTH,
    PLATES,
    WEEKDAYS,
)
from .feeder import is_wet_feeder
from .litter import is_litter_box
from .schedule import Schedule

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


async def _validate(hass, email: str, password: str) -> tuple[str, str, list[dict]]:
    """Login testen; liefert Token, Login-Land und alle Geräte des Kontos.

    Versucht Land „US“ und das Land der HA-Installation (z. B. „DE“). Ein Fehler bei
    einem Land bricht nicht ab; erst wenn alle scheitern, wird der Fehler gemeldet.
    """
    countries = [LOGIN_COUNTRY]
    if hass.config.country and hass.config.country.upper() not in countries:
        countries.append(hass.config.country.upper())
    result: tuple[str, str, list[dict]] | None = None
    failures: list[tuple[str, PetlibroError]] = []
    for country in countries:
        api = PetlibroApi(
            async_get_clientsession(hass), email, password, hass.config.time_zone, country=country
        )
        try:
            token = await api.login()
            devices = await api.list_devices()
        except PetlibroError as err:
            _LOGGER.warning("Petlibro-Anmeldung mit Land %s fehlgeschlagen: %s", country, err)
            failures.append((country, err))
            continue
        _LOGGER.info(
            "Petlibro-Konto (Land %s) meldet %s Geräte: %s",
            country,
            len(devices),
            [(d.get("productName"), d.get("deviceShareState")) for d in devices],
        )
        if result is None or (devices and not result[2]):
            result = (token, country, devices)
        if any(is_wet_feeder(d) or is_litter_box(d) for d in devices):
            return token, country, devices
    if result is not None:
        return result
    summary = "; ".join(f"{c}: {e}" for c, e in failures)
    if all(isinstance(e, PetlibroAuthError) for _, e in failures):
        raise PetlibroAuthError(summary)
    raise PetlibroError(summary)


def _describe_devices(devices: list[dict]) -> str:
    if not devices:
        return "keine"
    return ", ".join(
        f"{d.get('name') or '?'} ({d.get('productName') or d.get('productIdentifier') or '?'})"
        for d in devices
    )


class PetlibroPilotConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        found = ""
        detail = ""
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            await self.async_set_unique_id(email.lower())
            self._abort_if_unique_id_configured()
            try:
                token, country, devices = await _validate(self.hass, email, password)
            except PetlibroAuthError as err:
                errors["base"] = (
                    "password_too_long"
                    if len(password) > PASSWORD_MAX_LENGTH
                    else "invalid_auth"
                )
                detail = str(err)
            except PetlibroError as err:
                errors["base"] = "cannot_connect"
                detail = str(err)
            else:
                if not any(is_wet_feeder(d) or is_litter_box(d) for d in devices):
                    errors["base"] = "no_devices" if not devices else "no_wet_feeder"
                    found = _describe_devices(devices)
                else:
                    return self.async_create_entry(
                        title=f"Petlibro ({email})",
                        data={
                            CONF_EMAIL: email,
                            CONF_PASSWORD: password,
                            CONF_TOKEN: token,
                            CONF_COUNTRY: country,
                        },
                        options={CONF_SCHEDULES: []},
                    )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(STEP_USER_SCHEMA, user_input or {}),
            errors=errors,
            description_placeholders={"found": found, "detail": detail},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        detail = ""
        entry = self._get_reauth_entry()
        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            try:
                token, country, _ = await _validate(self.hass, entry.data[CONF_EMAIL], password)
            except PetlibroAuthError as err:
                errors["base"] = (
                    "password_too_long" if len(password) > PASSWORD_MAX_LENGTH else "invalid_auth"
                )
                detail = str(err)
            except PetlibroError as err:
                errors["base"] = "cannot_connect"
                detail = str(err)
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: password, CONF_TOKEN: token, CONF_COUNTRY: country}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    )
                }
            ),
            description_placeholders={"email": entry.data[CONF_EMAIL], "detail": detail},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PetlibroOptionsFlow()


class PetlibroOptionsFlow(OptionsFlow):
    """Zeitpläne verwalten."""

    def __init__(self) -> None:
        self._schedules: list[dict] | None = None
        self._editing: str | None = None

    @property
    def schedules(self) -> list[dict]:
        if self._schedules is None:
            self._schedules = [dict(s) for s in self.config_entry.options.get(CONF_SCHEDULES, [])]
        return self._schedules

    def _feeders(self) -> dict[str, str]:
        runtime = getattr(self.config_entry, "runtime_data", None)
        if runtime is None:
            return {}
        return {sn: f.name for sn, f in runtime.feeders.items()}

    def _save(self) -> ConfigFlowResult:
        return self.async_create_entry(
            data={**self.config_entry.options, CONF_SCHEDULES: self.schedules}
        )

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        menu = ["add"]
        if self.schedules:
            menu += ["edit", "delete"]
        return self.async_show_menu(
            step_id="init",
            menu_options=menu,
            description_placeholders={"list": self._list_text()},
        )

    def _list_text(self) -> str:
        lines = []
        for raw in self.schedules:
            try:
                lines.append("• " + Schedule.from_dict(raw).describe())
            except (ValueError, TypeError):
                continue
        return "\n".join(lines) or "Noch keine Zeitpläne."

    def _schedule_schema(self, defaults: dict) -> vol.Schema:
        feeders = self._feeders()
        fields: dict[Any, Any] = {
            vol.Required("name", default=defaults.get("name", "Futter")): TextSelector(),
            vol.Required("weekdays", default=defaults.get("weekdays", list(WEEKDAYS))): SelectSelector(
                SelectSelectorConfig(
                    options=list(WEEKDAYS),
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                    translation_key="weekday",
                )
            ),
            vol.Required("time", default=defaults.get("time", "08:00")): TimeSelector(),
            vol.Required("plate", default=str(defaults.get("plate", 1))): SelectSelector(
                SelectSelectorConfig(
                    options=[str(p) for p in PLATES],
                    mode=SelectSelectorMode.LIST,
                    translation_key="plate",
                )
            ),
            vol.Required(
                "duration", default=defaults.get("duration", DEFAULT_DURATION_MIN)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_DURATION_MIN,
                    max=MAX_DURATION_MIN,
                    step=1,
                    unit_of_measurement="min",
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
        if len(feeders) > 1:
            default_sn = defaults.get("device_sn") or next(iter(feeders))
            fields[vol.Required("device_sn", default=default_sn)] = SelectSelector(
                SelectSelectorConfig(
                    options=[SelectOptionDict(value=sn, label=name) for sn, name in feeders.items()]
                )
            )
        return vol.Schema(fields)

    def _from_input(self, user_input: dict, schedule_id: str) -> dict:
        feeders = self._feeders()
        device_sn = user_input.get("device_sn") or (next(iter(feeders)) if feeders else "")
        sched = Schedule.from_dict(
            {
                "id": schedule_id,
                "name": user_input["name"].strip() or "Futter",
                "device_sn": device_sn,
                "weekdays": user_input["weekdays"],
                "time": user_input["time"],
                "plate": int(user_input["plate"]),
                "duration": int(user_input["duration"]),
            }
        )
        return sched.to_dict()

    async def async_step_add(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input.get("weekdays"):
                errors["weekdays"] = "no_weekday"
            else:
                self.schedules.append(self._from_input(user_input, uuid.uuid4().hex))
                return self._save()
        return self.async_show_form(
            step_id="add",
            data_schema=self._schedule_schema(user_input or {}),
            errors=errors,
        )

    async def async_step_edit(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._editing = user_input["schedule"]
            return await self.async_step_edit_form()
        return self.async_show_form(
            step_id="edit",
            data_schema=vol.Schema({vol.Required("schedule"): self._schedule_picker(False)}),
        )

    async def async_step_edit_form(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = next((s for s in self.schedules if s["id"] == self._editing), None)
        if current is None:
            return self.async_abort(reason="schedule_missing")
        if user_input is not None:
            if not user_input.get("weekdays"):
                errors["weekdays"] = "no_weekday"
            else:
                updated = self._from_input(user_input, current["id"])
                self._schedules = [updated if s["id"] == current["id"] else s for s in self.schedules]
                return self._save()
        return self.async_show_form(
            step_id="edit_form",
            data_schema=self._schedule_schema(user_input or current),
            errors=errors,
        )

    async def async_step_delete(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            remove = set(user_input.get("schedules", []))
            self._schedules = [s for s in self.schedules if s["id"] not in remove]
            return self._save()
        return self.async_show_form(
            step_id="delete",
            data_schema=vol.Schema({vol.Required("schedules"): self._schedule_picker(True)}),
        )

    def _schedule_picker(self, multiple: bool) -> SelectSelector:
        options = []
        for raw in self.schedules:
            try:
                label = Schedule.from_dict(raw).describe()
            except (ValueError, TypeError):
                label = raw.get("name", raw["id"])
            options.append(SelectOptionDict(value=raw["id"], label=label))
        return SelectSelector(
            SelectSelectorConfig(options=options, multiple=multiple, mode=SelectSelectorMode.LIST)
        )
