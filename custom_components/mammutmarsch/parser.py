"""Turn backend payloads into plain data objects (no Home Assistant imports)."""
from __future__ import annotations

import html
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from .const import WEBSITE

_NAME_SUFFIX = re.compile(r"\s*-?\s*\d+(?:\s*/\s*\d+)*\s*(?:KM|MI)\s*$", re.I)
_MILES = re.compile(r"\bMI\s*$", re.I)
# "Start/Ziel:", "Start- und Zielort:", "Start-/Zielort:", "Start- und Ziellocation:",
# "Start/Ziel (Zieladresse für die Anreise; ...) :", "Start and finish:".
# "Startorte: 30 KM: ..." (several start places) stays as it is.
_ADDRESS_PREFIX = re.compile(r"^\s*start[^:]{0,100}?(?:ziel|finish|m[åa]l)[^:]{0,100}:\s*", re.I)
_UNKNOWN = re.compile(r"bekannt gegeben|to be announced|\bTBA\b|offentliggøres|annonceres", re.I)
_TAG = re.compile(r"<[^>]+>")
_SECTION_START = re.compile(r"(?:Uhrzeit|Time|Tidspunkt|Tid)\s*:", re.I)
_SECTION_END = re.compile(
    r"(?:Start\s*(?:-|/|&)|Startort|Start and|Start og|Location|Infos? zum|Info about)", re.I
)
_AMPM = r"(?:Uhr|h|[ap]\.?\s?m\.?)?"
_WINDOW = re.compile(
    r"(\d{1,2})[:.](\d{2})\s*(" + _AMPM + r")\s*(?:und|and|og|och|y|bis|to|-|–)\s*"
    r"(\d{1,2})[:.](\d{2})\s*(" + _AMPM + r")\s*(?:\(([^)]*)\))?",
    re.I,
)
_DANGLING = re.compile(r"zwischen|between|mellem|sowie|and\s*$", re.I)
_ALL_DISTANCES = re.compile(r"beide|alle|all|both|begge", re.I)

EVENT_TYPES = {
    "DAY_MARCH": "day_march",
    "NIGHT_MARCH": "night_march",
    "SPECIAL_FORMAT": "special_format",
}


@dataclass
class StartWindow:
    start: str
    end: str
    distance: str | None  # None = every distance

    def label(self) -> str:
        text = self.start if self.start == self.end else f"{self.start}–{self.end}"
        return f"{text} ({self.distance})" if self.distance else text


@dataclass
class StartTimes:
    windows: list[StartWindow] = field(default_factory=list)
    complete: bool = True
    source: str | None = None  # start_times, ticket, excerpt, starting_groups

    @property
    def known(self) -> bool:
        return bool(self.windows)

    def text(self) -> str | None:
        if not self.windows:
            return None
        text = ", ".join(w.label() for w in self.windows)
        return text if self.complete else f"{text} […]"


@dataclass
class Ticket:
    id: int
    event_id: int | None
    event_name: str
    name: str
    date: date
    city: str | None
    address: str | None
    distance: int | None
    unit: str
    status: str | None
    starting_group: str | None
    start_time: str | None
    finish_time: str | None = None

    @property
    def distance_label(self) -> str | None:
        return f"{self.distance} {self.unit}" if self.distance else None

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["date"] = self.date.isoformat()
        data["distance_label"] = self.distance_label
        return data


@dataclass
class MarchEvent:
    id: int
    name: str
    full_name: str
    slug: str | None
    date: date
    city: str | None
    country: str | None
    address: str | None
    distances: list[int]
    unit: str
    event_type: str | None
    image: str | None
    start_times: StartTimes
    bookable: bool
    sales_closed: bool
    price_from: float | None
    price_to: float | None
    currency: str | None
    ticket: Ticket | None = None

    @property
    def url(self) -> str | None:
        return f"{WEBSITE}/events/{self.slug}" if self.slug else None

    @property
    def distances_label(self) -> str:
        if not self.distances:
            return ""
        return "/".join(str(d) for d in self.distances) + f" {self.unit}"

    @property
    def location(self) -> str:
        """Address if published, otherwise city and country."""
        if self.address:
            return self.address
        return ", ".join(p for p in (self.city, self.country) if p)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "full_name": self.full_name,
            "date": self.date.isoformat(),
            "city": self.city,
            "country": self.country,
            "address": self.address,
            "location": self.location,
            "distances": self.distances,
            "unit": self.unit,
            "distances_label": self.distances_label,
            "event_type": self.event_type,
            "image": self.image,
            "url": self.url,
            "start_times": self.start_times.text(),
            "start_times_complete": self.start_times.complete,
            "start_windows": [asdict(w) for w in self.start_times.windows],
            "start_times_source": self.start_times.source,
            "bookable": self.bookable,
            "sales_closed": self.sales_closed,
            "price_from": self.price_from,
            "price_to": self.price_to,
            "currency": self.currency,
            "ticket": self.ticket.as_dict() if self.ticket else None,
        }


def parse_date(value: Any) -> date | None:
    """Backend dates are midnight UTC, the date part is the local event day."""
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def clean_name(name: str) -> str:
    return _NAME_SUFFIX.sub("", name or "").strip(" -") or (name or "").strip()


def distance_unit(name: str) -> str:
    return "mi" if _MILES.search(name or "") else "km"


def clean_address(address: Any) -> str | None:
    if not isinstance(address, str):
        return None
    text = _ADDRESS_PREFIX.sub("", html.unescape(address)).strip()
    if not text or _UNKNOWN.search(text):
        return None
    return text


def _plain(text: str) -> str:
    text = html.unescape(_TAG.sub(" ", text))
    return re.sub(r"\s+", " ", text).strip()


def _distance_label(raw: str | None, unit: str) -> str | None:
    if not raw or _ALL_DISTANCES.search(raw):
        return None
    match = re.search(r"(\d+)\s*(KM|MI)?", raw, re.I)
    if not match:
        return raw.strip()
    found_unit = (match.group(2) or unit).lower()
    return f"{match.group(1)} {found_unit}"


def _clock(hour: str, minute: str, suffix: str | None) -> str:
    """24 h clock; English texts use 'a.m.' / 'p.m.'."""
    h = int(hour)
    if suffix and suffix.lower().startswith("p") and h < 12:
        h += 12
    elif suffix and suffix.lower().startswith("a") and h == 12:
        h = 0
    return f"{h:02d}:{minute}"


def parse_start_times(text: Any, source: str, unit: str = "km") -> StartTimes:
    """Read start windows from a free text such as
    'in Startgruppen, voraussichtlich zwischen 06:15 Uhr und 07:45 Uhr (60 KM), ...'.
    """
    if not isinstance(text, str) or not text.strip():
        return StartTimes(source=None)
    plain = _plain(text)
    section = plain
    marker = _SECTION_START.search(plain)
    if marker:
        section = plain[marker.end():]
        end = _SECTION_END.search(section)
        if end:
            section = section[: end.start()]
    elif source != "start_times":
        # Excerpts without a time section are only marketing text.
        return StartTimes(source=None)

    windows: list[StartWindow] = []
    last_end = 0
    for m in _WINDOW.finditer(section):
        windows.append(
            StartWindow(
                start=_clock(m.group(1), m.group(2), m.group(3)),
                end=_clock(m.group(4), m.group(5), m.group(6)),
                distance=_distance_label(m.group(7), unit),
            )
        )
        last_end = m.end()
    if not windows:
        return StartTimes(source=None)
    complete = True
    if source == "excerpt" and _DANGLING.search(section[last_end:]):
        complete = False
    return StartTimes(windows=windows, complete=complete, source=source)


_CLOCK = re.compile(r"(\d{1,2}):(\d{2})")


def start_times_from_groups(payload: Any, distance: str | None) -> StartTimes:
    """Derive a start window from the starting groups a ticket can choose
    (``GET /tickets/{id}/starting-groups``): earliest to latest group time.

    The groups only cover the ticket's distance, so the window is labelled
    with it. No groups (selection not open yet) means no window.
    """
    data = payload.get("data", payload) if isinstance(payload, dict) else payload
    groups = data.get("groups") if isinstance(data, dict) else data
    if not isinstance(groups, list):
        return StartTimes(source=None)
    times: list[str] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        raw = group.get("time") or group.get("startTime")
        match = _CLOCK.search(raw) if isinstance(raw, str) else None
        if match:
            times.append(f"{int(match.group(1)):02d}:{match.group(2)}")
    if not times:
        return StartTimes(source=None)
    return StartTimes(
        windows=[StartWindow(start=min(times), end=max(times), distance=distance)],
        complete=True,
        source="starting_groups",
    )


def best_start_times(
    event: dict[str, Any], ticket_description: str | None, unit: str
) -> StartTimes:
    for text, source in (
        (event.get("startTimes"), "start_times"),
        (ticket_description, "ticket"),
        (event.get("description"), "ticket"),
        (event.get("descriptionExcerpt"), "excerpt"),
    ):
        times = parse_start_times(text, source, unit)
        if times.known:
            return times
    return StartTimes(source=None)


def _cents(value: Any) -> float | None:
    return round(value / 100, 2) if isinstance(value, (int, float)) else None


def parse_ticket(raw: dict[str, Any]) -> Ticket | None:
    day = parse_date(raw.get("eventDate"))
    if day is None or raw.get("id") is None:
        return None
    event_name = raw.get("eventName") or ""
    group = raw.get("startingGroup") if isinstance(raw.get("startingGroup"), dict) else None
    distance = raw.get("distance")
    return Ticket(
        id=raw["id"],
        event_id=raw.get("eventId"),
        event_name=event_name,
        name=clean_name(event_name),
        date=day,
        city=raw.get("eventCity"),
        address=clean_address(raw.get("eventAddress")),
        distance=distance if isinstance(distance, int) else None,
        unit=distance_unit(event_name),
        status=raw.get("status"),
        starting_group=group.get("name") if group else None,
        start_time=group.get("time") if group else None,
        finish_time=raw.get("certificateFinishTime") or None,
    )


def ticket_description(raw: dict[str, Any]) -> str | None:
    event = raw.get("event")
    if isinstance(event, dict) and isinstance(event.get("description"), str):
        return event["description"]
    return None


def parse_events(
    raw_events: list[dict[str, Any]], raw_tickets: list[dict[str, Any]] | None = None
) -> tuple[list[MarchEvent], list[Ticket]]:
    """Events sorted by date, with the user's upcoming ticket attached."""
    tickets: list[Ticket] = []
    by_event: dict[int, tuple[Ticket, str | None]] = {}
    for raw in raw_tickets or []:
        if raw.get("status") not in (None, "ACTIVE"):
            continue
        ticket = parse_ticket(raw)
        if ticket is None:
            continue
        tickets.append(ticket)
        if ticket.event_id is not None:
            by_event[ticket.event_id] = (ticket, ticket_description(raw))

    events: list[MarchEvent] = []
    for raw in raw_events:
        day = parse_date(raw.get("date"))
        if day is None or raw.get("id") is None:
            continue
        full_name = raw.get("name") or ""
        unit = distance_unit(full_name)
        linked = by_event.get(raw["id"])
        distances = [d for d in raw.get("distances") or [] if isinstance(d, int)]
        events.append(
            MarchEvent(
                id=raw["id"],
                name=clean_name(full_name),
                full_name=full_name,
                slug=raw.get("slug"),
                date=day,
                city=raw.get("city"),
                country=raw.get("eventCountry") or (raw.get("country") or "").upper() or None,
                address=clean_address(raw.get("address")),
                distances=sorted(distances),
                unit=unit,
                event_type=EVENT_TYPES.get(raw.get("eventType"), (raw.get("eventType") or "").lower() or None),
                image=raw.get("image"),
                start_times=best_start_times(raw, linked[1] if linked else None, unit),
                bookable=bool(raw.get("hasPurchasableVariants")) and not raw.get("ticketSalesClosed"),
                sales_closed=bool(raw.get("ticketSalesClosed")),
                price_from=_cents(raw.get("priceFrom")),
                price_to=_cents(raw.get("priceTo")),
                currency=raw.get("currency"),
                ticket=linked[0] if linked else None,
            )
        )
    events.sort(key=lambda e: (e.date, e.name))
    tickets.sort(key=lambda t: (t.date, t.name))
    return events, tickets


def parse_results(raw_tickets: list[dict[str, Any]]) -> list[Ticket]:
    """Past tickets, newest first. finish_time is None if not finished."""
    results = [t for t in (parse_ticket(r) for r in raw_tickets) if t is not None]
    results.sort(key=lambda t: t.date, reverse=True)
    return results


def snapshot(events: list[MarchEvent], results: list[Ticket] | None) -> dict[str, dict[str, Any]]:
    """Comparable state per event for change detection."""
    state: dict[str, dict[str, Any]] = {}
    for e in events:
        state[f"event:{e.id}"] = {
            "name": e.name,
            "date": e.date.isoformat(),
            "address": e.address,
            "start_times": e.start_times.text(),
            "registration": e.ticket.distance_label if e.ticket else None,
            "starting_group": (
                f"{e.ticket.starting_group}, {e.ticket.start_time}"
                if e.ticket and e.ticket.starting_group
                else None
            ),
        }
    for r in results or []:
        state[f"result:{r.id}"] = {
            "name": r.name,
            "date": r.date.isoformat(),
            "finish_time": r.finish_time,
        }
    return state


FIELD_KINDS = {
    "date": "date_changed",
    "address": "location_changed",
    "start_times": "start_times_changed",
    "registration": "registration_changed",
    "starting_group": "starting_group_changed",
    "finish_time": "result_added",
}


def diff(
    old: dict[str, dict[str, Any]],
    new: dict[str, dict[str, Any]],
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Changes between two snapshots, in the spirit of the n8n watcher.

    Events drop out of the list once they took place; that is not reported.
    """
    changes: list[dict[str, Any]] = []
    for key, now in new.items():
        before = old.get(key)
        kind_prefix, _, ident = key.partition(":")
        base = {"id": int(ident), "name": now["name"], "date": now["date"]}
        if before is None:
            if kind_prefix == "event":
                changes.append({**base, "kind": "event_added"})
                if now.get("registration"):
                    changes.append({**base, "kind": "registration_added", "new": now["registration"]})
            elif now.get("finish_time"):
                changes.append({**base, "kind": "result_added", "new": now["finish_time"]})
            continue
        for fld, kind in FIELD_KINDS.items():
            if fld in now and now.get(fld) != before.get(fld):
                if fld == "registration":
                    kind = (
                        "registration_added" if not before.get(fld)
                        else "registration_removed" if not now.get(fld)
                        else kind
                    )
                if fld == "finish_time" and not now.get(fld):
                    continue
                changes.append({**base, "kind": kind, "old": before.get(fld), "new": now.get(fld)})
    for key, before in old.items():
        if key not in new and key.startswith("event:"):
            if today and before["date"] <= today.isoformat():
                continue
            changes.append(
                {"id": int(key.partition(":")[2]), "name": before["name"],
                 "date": before["date"], "kind": "event_removed"}
            )
    return changes
