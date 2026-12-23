"""Calendars for Mammutmarsch: all events and, with a login, own marches."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import MammutConfigEntry
from .coordinator import MammutCoordinator, MammutData
from .entity import MammutEntity
from .parser import MarchEvent, Ticket


def _event_description(event: MarchEvent) -> str:
    lines = [event.full_name]
    if event.distances_label:
        lines.append(f"Distanzen / distances: {event.distances_label}")
    windows = event.start_times.text() or "nicht angegeben / not specified"
    lines.append(f"Startfenster / start windows: {windows}")
    if event.ticket:
        group = event.ticket.starting_group or "–"
        if event.ticket.start_time:
            group = f"{group}, {event.ticket.start_time}"
        lines.append(f"Ticket: {event.ticket.distance_label} · {group}")
    if event.url:
        lines.append(event.url)
    return "\n".join(lines)


def _all_events(data: MammutData) -> list[CalendarEvent]:
    return [
        CalendarEvent(
            start=e.date,
            end=e.date + timedelta(days=1),
            summary=f"{e.name} {e.distances_label}".strip(),
            location=e.location or None,
            description=_event_description(e),
            uid=f"mammutmarsch-event-{e.id}",
        )
        for e in data.events
    ]


def _ticket_summary(ticket: Ticket) -> str:
    text = f"{ticket.name} {ticket.distance_label or ''}".strip()
    if ticket.starting_group:
        group = ticket.starting_group
        if ticket.start_time:
            group = f"{group}, {ticket.start_time}"
        text = f"{text} · {group}"
    return text


def _own_marches(data: MammutData) -> list[CalendarEvent]:
    items: list[CalendarEvent] = []
    for t in data.tickets:
        event = data.event_for(t)
        items.append(
            CalendarEvent(
                start=t.date,
                end=t.date + timedelta(days=1),
                summary=_ticket_summary(t),
                location=(event.location if event else t.address or t.city) or None,
                description=_event_description(event) if event else t.event_name,
                uid=f"mammutmarsch-ticket-{t.id}",
            )
        )
    for r in data.results:
        summary = f"{r.name} {r.distance_label or ''}".strip()
        if r.finish_time:
            summary = f"{summary} · {r.finish_time} h"
        items.append(
            CalendarEvent(
                start=r.date,
                end=r.date + timedelta(days=1),
                summary=summary,
                location=r.address or r.city,
                description=r.event_name,
                uid=f"mammutmarsch-ticket-{r.id}",
            )
        )
    items.sort(key=lambda e: e.start)
    return items


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MammutConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities = [MammutCalendar(coordinator, "events", _all_events)]
    if coordinator.client.has_login:
        entities.append(
            MammutCalendar(coordinator, "my_marches", _own_marches, needs_login=True)
        )
    async_add_entities(entities)


def _day(value: date | datetime) -> date:
    return value.date() if isinstance(value, datetime) else value


class MammutCalendar(MammutEntity, CalendarEntity):
    def __init__(
        self, coordinator: MammutCoordinator, key: str, build, needs_login: bool = False
    ) -> None:
        super().__init__(coordinator, f"calendar_{key}")
        self._needs_login = needs_login
        self._attr_translation_key = key
        self._build = build

    @property
    def available(self) -> bool:
        return super().available and (
            not self._needs_login or self.coordinator.data.tickets_known
        )

    def _items(self) -> list[CalendarEvent]:
        return self._build(self.coordinator.data)

    @property
    def event(self) -> CalendarEvent | None:
        today = dt_util.now().date()
        return next((e for e in self._items() if _day(e.end) > today), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        start, end = _day(dt_util.as_local(start_date)), _day(dt_util.as_local(end_date))
        return [e for e in self._items() if _day(e.end) > start and _day(e.start) <= end]
