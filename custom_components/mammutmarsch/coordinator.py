"""DataUpdateCoordinator for the Mammutmarsch integration."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import MammutAuthError, MammutClient, MammutError
from .const import (
    CONF_UPDATE_HOURS,
    DEFAULT_UPDATE_HOURS,
    DOMAIN,
    EVENT_CHANGED,
    MIN_UPDATE_HOURS,
)
from .parser import (
    MarchEvent,
    Ticket,
    diff,
    parse_events,
    parse_results,
    snapshot,
    start_times_from_groups,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class MammutData:
    events: list[MarchEvent]
    tickets: list[Ticket]
    results: list[Ticket]
    has_login: bool
    updated: datetime
    # False until the tickets were fetched once: "0 registrations" would be a
    # wrong value then, so the ticket entities are unavailable instead.
    tickets_known: bool = False
    errors: dict[str, str] = field(default_factory=dict)

    def next_event(self) -> MarchEvent | None:
        today = dt_util.now().date()
        return next((e for e in self.events if e.date >= today), None)

    def upcoming_tickets(self) -> list[Ticket]:
        today = dt_util.now().date()
        return [t for t in self.tickets if t.date >= today]

    def next_ticket(self) -> Ticket | None:
        upcoming = self.upcoming_tickets()
        return upcoming[0] if upcoming else None

    def event_for(self, ticket: Ticket) -> MarchEvent | None:
        return next((e for e in self.events if e.id == ticket.event_id), None)

    def last_result(self) -> Ticket | None:
        return next((r for r in self.results if r.finish_time), None)

    def as_dict(self) -> dict[str, Any]:
        """Payload for the Lovelace card (websocket)."""
        return {
            "updated": self.updated.isoformat(),
            "has_login": self.has_login,
            "events": [e.as_dict() for e in self.events],
            "tickets": [t.as_dict() for t in self.tickets],
            "results": [r.as_dict() for r in self.results],
            "errors": self.errors,
        }


class MammutCoordinator(DataUpdateCoordinator[MammutData]):
    """Polls the public event list and, with a login, the user's tickets."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: MammutClient) -> None:
        self.client = client
        self._snapshot: dict[str, dict[str, Any]] | None = None
        self._reauth_started = False
        hours = max(
            entry.options.get(CONF_UPDATE_HOURS, DEFAULT_UPDATE_HOURS),
            MIN_UPDATE_HOURS,
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(hours=hours),
        )

    async def _tickets(self, errors: dict[str, str]) -> tuple[list | None, list | None]:
        """Ticket failures must not take the public events down."""
        if not self.client.has_login:
            return None, None
        try:
            upcoming = await self.client.async_get_tickets("upcomingOnly")
            past = await self.client.async_get_tickets("pastOnly")
        except MammutAuthError as err:
            errors["tickets"] = f"login: {err}"
            if not self._reauth_started:
                self._reauth_started = True
                _LOGGER.warning("Mammutmarsch login rejected, sign in again: %s", err)
                self.config_entry.async_start_reauth(self.hass)
            return None, None
        except MammutError as err:
            errors["tickets"] = str(err)
            _LOGGER.debug("Ticket request failed: %s", err)
            return None, None
        self._reauth_started = False
        return upcoming, past

    async def _async_update_data(self) -> MammutData:
        errors: dict[str, str] = {}
        try:
            raw_events = await self.client.async_get_events()
        except MammutError as err:
            raise UpdateFailed(str(err)) from err
        if not raw_events:
            # Same guard as the n8n watcher: an empty list is a backend
            # problem, not 35 removed events.
            raise UpdateFailed("Backend returned no events")

        upcoming, past = await self._tickets(errors)
        previous = self.data
        if upcoming is None and previous is not None and self.client.has_login:
            # Keep the last known tickets instead of reporting them as gone.
            tickets_raw_missing = True
        else:
            tickets_raw_missing = False

        events, tickets = parse_events(raw_events, upcoming)
        results = parse_results(past) if past is not None else []
        if tickets_raw_missing:
            tickets, results = previous.tickets, previous.results
            known = {t.event_id: t for t in tickets}
            for event in events:
                event.ticket = known.get(event.id)

        await self._derive_start_windows(events, fresh=upcoming is not None)

        data = MammutData(
            events=events,
            tickets=tickets,
            results=results,
            has_login=self.client.has_login,
            updated=dt_util.utcnow(),
            tickets_known=upcoming is not None
            or (previous is not None and previous.tickets_known),
            errors=errors,
        )
        self._report_changes(data, skip_tickets=tickets_raw_missing or upcoming is None)
        return data

    async def _derive_start_windows(self, events: list[MarchEvent], fresh: bool) -> None:
        """Events without published start windows: derive them from the
        starting groups the own ticket can choose. Failures keep the last
        derived window and never take the update down."""
        previous = {e.id: e.start_times for e in (self.data.events if self.data else [])}
        for event in events:
            if event.start_times.known or not event.ticket:
                continue
            derived = None
            if fresh and self.client.has_login:
                try:
                    payload = await self.client.async_get_ticket_starting_groups(event.ticket.id)
                    derived = start_times_from_groups(payload, event.ticket.distance_label)
                except MammutError as err:
                    _LOGGER.debug("Starting groups for ticket %s failed: %s", event.ticket.id, err)
            if derived is None:
                old = previous.get(event.id)
                if old is not None and old.source == "starting_groups":
                    derived = old
            if derived is not None and derived.known:
                event.start_times = derived

    def _report_changes(self, data: MammutData, skip_tickets: bool) -> None:
        new = snapshot(data.events, data.results)
        old = self._snapshot
        if skip_tickets and old is not None:
            # Without fresh ticket data, registration fields stay as they were.
            for key, value in new.items():
                if key in old:
                    for fld in ("registration", "starting_group"):
                        value[fld] = old[key].get(fld)
            new.update({k: v for k, v in old.items() if k.startswith("result:")})
        self._snapshot = new
        if old is None:
            return  # baseline after start-up, nothing to report
        for change in diff(old, new, dt_util.now().date()):
            self.hass.bus.async_fire(
                EVENT_CHANGED, {**change, "entry_id": self.config_entry.entry_id}
            )
