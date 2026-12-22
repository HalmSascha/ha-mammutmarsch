"""Config flow for Mammutmarsch."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MammutAuthError, MammutClient, MammutError, async_login
from .const import (
    CONF_LOCALE,
    CONF_REFRESH_TOKEN,
    CONF_UPDATE_HOURS,
    CONF_USER_ID,
    DEFAULT_LOCALE,
    DEFAULT_UPDATE_HOURS,
    DOMAIN,
    LOCALES,
    MAX_UPDATE_HOURS,
    MIN_UPDATE_HOURS,
)

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)
LOCALE_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=LOCALES,
        translation_key="locale",
        mode=selector.SelectSelectorMode.DROPDOWN,
    )
)
PUBLIC_UNIQUE_ID = "public"


def _user_schema(default_locale: str) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_EMAIL): str,
            vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR,
            vol.Required(CONF_LOCALE, default=default_locale): LOCALE_SELECTOR,
        }
    )


REAUTH_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR})


class MammutConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Mammutmarsch."""

    VERSION = 1

    async def _async_check(
        self, email: str | None, password: str | None, locale: str
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        """Reach the event list, log in if credentials are given."""
        session = async_get_clientsession(self.hass)
        try:
            await MammutClient(session, locale).async_get_events()
            if not email:
                return {CONF_LOCALE: locale}, {}
            login = await async_login(session, email, password or "", locale)
        except MammutAuthError:
            return None, {"base": "invalid_auth"}
        except MammutError as err:
            _LOGGER.warning("Mammutmarsch backend not reachable: %s", err)
            return None, {"base": "cannot_connect"}
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unexpected error while setting up Mammutmarsch")
            return None, {"base": "unknown"}
        if login.get("user_id") is None:
            return None, {"base": "unknown"}
        return {
            CONF_LOCALE: locale,
            CONF_EMAIL: email,
            CONF_USER_ID: login["user_id"],
            CONF_REFRESH_TOKEN: login["refresh_token"],
        }, {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = (user_input.get(CONF_EMAIL) or "").strip() or None
            password = user_input.get(CONF_PASSWORD)
            if bool(email) != bool(password):
                errors["base"] = "incomplete_login"
            else:
                data, errors = await self._async_check(
                    email, password, user_input[CONF_LOCALE]
                )
                if data:
                    unique = str(data.get(CONF_USER_ID) or PUBLIC_UNIQUE_ID)
                    await self.async_set_unique_id(unique)
                    self._abort_if_unique_id_configured()
                    title = f"Mammutmarsch ({email})" if email else "Mammutmarsch"
                    return self.async_create_entry(title=title, data=data)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _user_schema(DEFAULT_LOCALE),
                {k: v for k, v in (user_input or {}).items() if k != CONF_PASSWORD},
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._async_check(
                entry.data[CONF_EMAIL],
                user_input[CONF_PASSWORD],
                entry.data.get(CONF_LOCALE, DEFAULT_LOCALE),
            )
            if data:
                if data[CONF_USER_ID] != entry.data.get(CONF_USER_ID):
                    return self.async_abort(reason="wrong_account")
                return self.async_update_reload_and_abort(entry, data=data)

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            description_placeholders={"email": entry.data.get(CONF_EMAIL, "")},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return MammutOptionsFlow()


class MammutOptionsFlow(OptionsFlow):
    """Update interval in hours and country site."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_UPDATE_HOURS,
                        default=options.get(CONF_UPDATE_HOURS, DEFAULT_UPDATE_HOURS),
                    ): vol.All(
                        selector.NumberSelector(
                            selector.NumberSelectorConfig(
                                min=MIN_UPDATE_HOURS,
                                max=MAX_UPDATE_HOURS,
                                step=1,
                                unit_of_measurement="h",
                                mode=selector.NumberSelectorMode.BOX,
                            )
                        ),
                        vol.Coerce(int),
                        vol.Range(min=MIN_UPDATE_HOURS, max=MAX_UPDATE_HOURS),
                    ),
                    vol.Required(
                        CONF_LOCALE,
                        default=options.get(
                            CONF_LOCALE,
                            self.config_entry.data.get(CONF_LOCALE, DEFAULT_LOCALE),
                        ),
                    ): LOCALE_SELECTOR,
                }
            ),
        )
