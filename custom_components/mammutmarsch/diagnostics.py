"""Diagnostics for Mammutmarsch (login data redacted)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from . import MammutConfigEntry
from .const import CONF_REFRESH_TOKEN, CONF_USER_ID

TO_REDACT = {CONF_EMAIL, CONF_PASSWORD, CONF_REFRESH_TOKEN, CONF_USER_ID}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MammutConfigEntry
) -> dict[str, Any]:
    data = entry.runtime_data.data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "has_login": data.has_login,
        "updated": data.updated.isoformat(),
        "event_count": len(data.events),
        # Public data from mammutmarsch.de, safe to share. The linked ticket is
        # not public and stays out.
        "events": [
            {k: v for k, v in e.as_dict().items() if k != "ticket"} for e in data.events
        ],
        # Only the shape of the user's tickets, no ids.
        "tickets": [
            {
                "date": t.date.isoformat(),
                "event": t.name,
                "distance": t.distance_label,
                "has_starting_group": bool(t.starting_group),
                "linked_to_event": t.event_id in {e.id for e in data.events},
            }
            for t in data.tickets
        ],
        "result_count": len(data.results),
        "results_with_time": sum(1 for r in data.results if r.finish_time),
        "errors": data.errors,
    }
