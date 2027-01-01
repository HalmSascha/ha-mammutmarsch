"""The Mammutmarsch integration (events and own tickets from mammutmarsch.de)."""
from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import MammutClient
from .const import (
    CARDS,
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
    """Serve the Lovelace cards and register the websocket command once."""
    www = Path(__file__).parent / "www"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(f"/{DOMAIN}/{name}", str(www / name), True) for name in CARDS]
    )
    if "frontend" in hass.config.components:
        # Loads the cards on every dashboard, no manual resource entry needed.
        for name, version in CARDS.items():
            add_extra_js_url(hass, f"/{DOMAIN}/{name}?v={version}")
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
        email=entry.data.get(CONF_EMAIL),
        password=entry.data.get(CONF_PASSWORD),
    )
    coordinator = MammutCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MammutConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
