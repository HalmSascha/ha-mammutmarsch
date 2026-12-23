"""Sensors for Mammutmarsch."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import MammutConfigEntry
from .coordinator import MammutCoordinator, MammutData
from .entity import MammutEntity
from .parser import MarchEvent, Ticket


@dataclass(frozen=True, kw_only=True)
class MammutSensorDescription(SensorEntityDescription):
    value_fn: Callable[[MammutData], Any]
    attrs_fn: Callable[[MammutData], dict[str, Any]] | None = None
    needs_login: bool = False


def _event_attrs(event: MarchEvent | None) -> dict[str, Any]:
    if event is None:
        return {}
    return {
        "event_name": event.name,
        "full_name": event.full_name,
        "location": event.location,
        "city": event.city,
        "country": event.country,
        "distances": event.distances_label,
        "start_times": event.start_times.text(),
        "event_type": event.event_type,
        "bookable": event.bookable,
        "price_from": event.price_from,
        "price_to": event.price_to,
        "currency": event.currency,
        "entity_picture": event.image,
        "url": event.url,
        "registered": event.ticket is not None,
    }


def _ticket_attrs(data: MammutData, ticket: Ticket | None) -> dict[str, Any]:
    if ticket is None:
        return {}
    event = data.event_for(ticket)
    return {
        "event_name": ticket.name,
        "distance": ticket.distance_label,
        "starting_group": ticket.starting_group,
        "start_time": ticket.start_time,
        "location": event.location if event else ticket.address or ticket.city,
        "start_times": event.start_times.text() if event else None,
        "entity_picture": event.image if event else None,
        "url": event.url if event else None,
    }


def _days_until(data: MammutData) -> int | None:
    ticket = data.next_ticket()
    if ticket is None:
        return None
    return (ticket.date - dt_util.now().date()).days


def _last_result_attrs(data: MammutData) -> dict[str, Any]:
    result = data.last_result()
    if result is None:
        return {}
    return {
        "event_name": result.name,
        "date": result.date.isoformat(),
        "distance": result.distance_label,
        "finished_marches": sum(1 for r in data.results if r.finish_time),
    }


SENSORS: tuple[MammutSensorDescription, ...] = (
    MammutSensorDescription(
        key="next_event",
        translation_key="next_event",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d: e.date if (e := d.next_event()) else None,
        attrs_fn=lambda d: _event_attrs(d.next_event()),
    ),
    MammutSensorDescription(
        key="events",
        translation_key="events",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: len(d.events),
        attrs_fn=lambda d: {"bookable": sum(1 for e in d.events if e.bookable)},
    ),
    MammutSensorDescription(
        key="next_march",
        translation_key="next_march",
        device_class=SensorDeviceClass.DATE,
        needs_login=True,
        value_fn=lambda d: t.date if (t := d.next_ticket()) else None,
        attrs_fn=lambda d: _ticket_attrs(d, d.next_ticket()),
    ),
    MammutSensorDescription(
        key="days_until_next_march",
        translation_key="days_until_next_march",
        native_unit_of_measurement=UnitOfTime.DAYS,
        needs_login=True,
        value_fn=_days_until,
    ),
    MammutSensorDescription(
        key="registrations",
        translation_key="registrations",
        state_class=SensorStateClass.MEASUREMENT,
        needs_login=True,
        value_fn=lambda d: len(d.upcoming_tickets()),
        attrs_fn=lambda d: {
            "without_starting_group": sum(
                1 for t in d.upcoming_tickets() if not t.starting_group
            )
        },
    ),
    MammutSensorDescription(
        key="last_result",
        translation_key="last_result",
        needs_login=True,
        value_fn=lambda d: r.finish_time if (r := d.last_result()) else None,
        attrs_fn=_last_result_attrs,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MammutConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        MammutSensor(coordinator, description)
        for description in SENSORS
        if coordinator.client.has_login or not description.needs_login
    )


class MammutSensor(MammutEntity, SensorEntity):
    entity_description: MammutSensorDescription

    def __init__(
        self, coordinator: MammutCoordinator, description: MammutSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        return super().available and (
            not self.entity_description.needs_login or self.coordinator.data.tickets_known
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def entity_picture(self) -> str | None:
        return self.extra_state_attributes.get("entity_picture")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        fn = self.entity_description.attrs_fn
        return fn(self.coordinator.data) if fn else {}
