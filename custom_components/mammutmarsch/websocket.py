"""Websocket command used by the Lovelace card.

Event lists are too large for state attributes (recorder limit), so the card
asks for them directly.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_get_data)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/data", vol.Optional("entry_id"): str}
)
@callback
def ws_get_data(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
        and (not msg.get("entry_id") or e.entry_id == msg["entry_id"])
    ]
    if not entries:
        connection.send_error(msg["id"], "not_found", "No loaded Mammutmarsch entry")
        return
    # Prefer an entry with login: it has the same events plus tickets.
    entries.sort(key=lambda e: not e.runtime_data.client.has_login)
    entry = entries[0]
    # No entry title here: it contains the account e-mail, and any signed-in
    # user can call this command.
    connection.send_result(
        msg["id"], {"entry_id": entry.entry_id, **entry.runtime_data.data.as_dict()}
    )
