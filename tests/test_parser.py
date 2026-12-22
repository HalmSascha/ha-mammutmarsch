"""Parser tests against real (trimmed) backend payloads."""
from __future__ import annotations

from datetime import date

from custom_components.mammutmarsch.parser import (
    clean_address,
    clean_name,
    diff,
    distance_unit,
    parse_events,
    parse_results,
    parse_start_times,
    start_times_from_groups,
    snapshot,
)

from .conftest import load


def _events(with_tickets: bool = True):
    tickets = load("tickets_upcoming.json")["data"]["tickets"] if with_tickets else None
    return parse_events(load("events.json")["data"]["events"], tickets)


def test_names_and_units() -> None:
    assert clean_name("Mammutmarsch Mannheim - 30/42/60 KM") == "Mammutmarsch Mannheim"
    assert clean_name("Mammutmarsch Birmingham 20/30 MI") == "Mammutmarsch Birmingham"
    assert clean_name("Mammutmarsch Ruhrgebiet") == "Mammutmarsch Ruhrgebiet"
    assert clean_name("Adventsmarsch Nürnberg") == "Adventsmarsch Nürnberg"
    assert distance_unit("Mammutmarsch Liverpool - 20/30 MI") == "mi"
    assert distance_unit("Mammutmarsch Mannheim - 30/42/60 KM") == "km"


def test_addresses() -> None:
    assert clean_address("Start/Ziel: Ehrenhof Schloss Mannheim, Bismarckstraße, 68161 Mannheim") == (
        "Ehrenhof Schloss Mannheim, Bismarckstraße, 68161 Mannheim"
    )
    assert clean_address("Start- und Zielort: Neuer Lustgarten Potsdam, X 13, 14467 Potsdam") == (
        "Neuer Lustgarten Potsdam, X 13, 14467 Potsdam"
    )
    assert clean_address("Start-/Zielort: Phoenix-West, Phoenixplatz 1, 44263 Dortmund").startswith("Phoenix")
    assert clean_address("Start- und Ziellocation: Volksfestplatz, 90478 Nürnberg") == "Volksfestplatz, 90478 Nürnberg"
    assert clean_address(
        "Start/Ziel (Zieladresse für die Anreise; ab dort der Beschilderung folgen.) : Großmarkt Hamburg"
    ) == "Großmarkt Hamburg"
    assert clean_address("Startorte: 30 KM: Innenhafen Duisburg").startswith("Startorte: 30 KM")
    assert clean_address("wird noch bekannt gegeben") is None
    assert clean_address(None) is None


def test_start_times_sources() -> None:
    structured = parse_start_times(
        "in Startgruppen; voraussichtlich zwischen 06:30 Uhr und 10:00 Uhr (beide Distanzen)",
        "start_times",
    )
    assert structured.text() == "06:30–10:00"

    excerpt = parse_start_times(
        "Datum: 27.03.2027 Uhrzeit: in Startgruppen , voraussichtlich zwischen 06:15 Uhr und "
        "07:45 Uhr (60 KM) , zwischen 06:15 Uhr und 08:30 Uhr (42 KM) sowie zwischen",
        "excerpt",
    )
    assert excerpt.text() == "06:15–07:45 (60 km), 06:15–08:30 (42 km) […]"
    assert not excerpt.complete

    marketing = parse_start_times("Liverpool, bist du bereit für den Mammutmarsch?", "excerpt")
    assert not marketing.known


def test_events_with_tickets() -> None:
    events, tickets = _events()
    by_name = {e.name: e for e in events}
    assert [e.date for e in events] == sorted(e.date for e in events)

    mannheim = by_name["Mammutmarsch Mannheim"]
    # Full ticket description beats the cut-off excerpt.
    assert mannheim.start_times.source == "ticket"
    assert mannheim.start_times.complete
    assert len(mannheim.start_times.windows) == 3
    assert mannheim.ticket.starting_group == "30KM: Startgruppe 21"
    assert mannheim.ticket.start_time == "09:30"
    assert mannheim.distances_label == "30/42/60 km"
    assert mannheim.price_from == 59.9

    liverpool = by_name["Mammutmarsch Liverpool"]
    assert liverpool.unit == "mi"
    assert liverpool.ticket.distance_label == "20 mi"
    assert liverpool.ticket.starting_group is None
    assert liverpool.address is None
    assert liverpool.location == "Liverpool, UK"
    assert liverpool.url == "https://mammutmarsch.de/events/mammothmarch-liverpool"

    potsdam = by_name["Mammutmarsch Potsdam"]
    assert potsdam.date == date(2027, 2, 27)
    assert not potsdam.start_times.known

    assert by_name["Nachtmammut Hamburg"].event_type == "night_march"
    assert by_name["Adventsmarsch Nürnberg"].event_type == "special_format"
    assert by_name["Mammutmarsch Valencia"].ticket is None
    assert len(tickets) == 4


def test_results() -> None:
    results = parse_results(load("tickets_past.json")["data"]["tickets"])
    assert results[0].date > results[-1].date
    finished = [r for r in results if r.finish_time]
    assert {r.finish_time for r in finished} == {"5:35", "6:00", "2:38"}
    hannover = next(r for r in results if "Hannover" in r.name)
    assert hannover.finish_time is None


def test_diff_reports_like_the_watcher() -> None:
    events, _ = _events(with_tickets=False)
    old = snapshot(events, [])
    events2, _ = _events(with_tickets=True)
    events2 = [e for e in events2 if "Valencia" not in e.name]
    results = parse_results(load("tickets_past.json")["data"]["tickets"])
    new = snapshot(events2, results)

    changes = diff(old, new, today=date(2026, 12, 22))
    kinds = {(c["kind"], c["name"]) for c in changes}
    assert ("registration_added", "Mammutmarsch Mannheim") in kinds
    assert ("starting_group_changed", "Mammutmarsch Potsdam") in kinds
    assert ("start_times_changed", "Mammutmarsch Mannheim") in kinds
    assert ("event_removed", "Mammutmarsch Valencia") in kinds
    assert ("result_added", "Mammutmarsch Bremen") in kinds
    assert not any(c["kind"] == "result_added" and "Hannover" in c["name"] for c in changes)

    # Past events drop out of the list without a removal message.
    assert not [c for c in diff(old, new, today=date(2027, 3, 1)) if c["kind"] == "event_removed"]
    assert diff(new, new) == []


def test_english_am_pm() -> None:
    times = parse_start_times(
        "in starting groups; expected to be between 6:30 a.m. and 10:00 a.m.", "start_times", "mi"
    )
    assert times.text() == "06:30–10:00"
    late = parse_start_times("between 11:30 am and 1:15 p.m.", "start_times")
    assert late.text() == "11:30–13:15"


def test_start_times_from_groups() -> None:
    payload = {"data": {"groups": [
        {"id": 1, "name": "A", "time": "9:50"},
        {"id": 2, "name": "B", "time": "08:30"},
        {"id": 3, "name": "C", "time": None},
    ]}}
    times = start_times_from_groups(payload, "30 km")
    assert times.text() == "08:30–09:50 (30 km)"
    assert times.source == "starting_groups"
    single = start_times_from_groups({"data": {"groups": [{"time": "10:00"}]}}, None)
    assert single.text() == "10:00"
    assert not start_times_from_groups({"data": {"groups": []}}, "30 km").known
    assert not start_times_from_groups({"success": False}, "30 km").known
