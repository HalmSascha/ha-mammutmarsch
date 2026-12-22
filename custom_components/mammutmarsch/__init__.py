"""The Mammutmarsch integration (events and own tickets from mammutmarsch.de)."""
from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import MammutClient
from .const import (
    CARD_FILENAME,
    CARD_URL_PATH,
    CARD_VERSION,
    CONF_LOCALE,
    CONF_REFRESH_TOKEN,
    DEFAULT_LOCALE,
    DOMAIN,
)
from .coordinator import MammutCoordinator
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS: list[Platform] = [Platform.CALENDAR, Platform.SENSOR]

type MammutConfigEntry = ConfigEntry[MammutCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the Lovelace card and register the websocket command once."""
    js_path = Path(__file__).parent / "www" / CARD_FILENAME
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL_PATH, str(js_path), True)]
    )
    if "frontend" in hass.config.components:
        # Loads the card on every dashboard, no manual resource entry needed.
        add_extra_js_url(hass, f"{CARD_URL_PATH}?v={CARD_VERSION}")
    async_register_websocket(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MammutConfigEntry) -> bool:
    session = async_get_clientsession(hass)

    def _store_refresh_token(token: str) -> None:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_REFRESH_TOKEN: token}
        )

    client = MammutClient(
        session,
        entry.options.get(CONF_LOCALE, entry.data.get(CONF_LOCALE, DEFAULT_LOCALE)),
        entry.data.get(CONF_REFRESH_TOKEN),
        on_refresh_token=_store_refresh_token,
    )
    coordinator = MammutCoordinator(hass, entry, client)
    coordinator.options_at_setup = dict(entry.options)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: MammutConfigEntry) -> None:
    """Reload on changed options, not on the rotated refresh token in data."""
    if dict(entry.options) != entry.runtime_data.options_at_setup:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: MammutConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
