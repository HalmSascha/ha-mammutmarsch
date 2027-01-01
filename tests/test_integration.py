"""Config flow, setup and entity tests against a mocked backend."""
from __future__ import annotations

import copy
import logging
from datetime import timedelta
from unittest.mock import patch

import aiohttp
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import TextSelector, TextSelectorType
import voluptuous_serialize
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.mammutmarsch.api import MammutError
from custom_components.mammutmarsch.const import (
    API_BASE,
    CONF_LOCALE,
    CONF_REFRESH_TOKEN,
    CONF_STORE_PASSWORD,
    CONF_UPDATE_HOURS,
    CONF_USER_ID,
    DOMAIN,
    EVENT_CHANGED,
)

from .conftest import load

EVENTS_URL = f"{API_BASE}/events?page=1&limit=100&status=ACTIVE"
UPCOMING_URL = f"{API_BASE}/tickets/?page=1&limit=100&upcomingOnly=true"
PAST_URL = f"{API_BASE}/tickets/?page=1&limit=100&pastOnly=true"
LOGIN_URL = f"{API_BASE}/users/login"
REFRESH_URL = f"{API_BASE}/users/refresh-token"
TODAY = "2026-12-22 12:00:00+01:00"


def _session(access: str, refresh: str) -> dict:
    return {"success": True, "user": {"id": 4711}, "session": {"accessToken": access, "refreshToken": refresh}}


def _mock_public(aioclient_mock: AiohttpClientMocker, events=None) -> None:
    aioclient_mock.get(EVENTS_URL, json=events or load("events.json"))


def _mock_login(aioclient_mock: AiohttpClientMocker, refresh_to: str = "rt-2") -> None:
    aioclient_mock.post(REFRESH_URL, json=_session("at-2", refresh_to))
    aioclient_mock.get(UPCOMING_URL, json=load("tickets_upcoming.json"))
    aioclient_mock.get(PAST_URL, json=load("tickets_past.json"))
    _mock_groups(aioclient_mock)


def _mock_groups(aioclient_mock: AiohttpClientMocker) -> None:
    # Potsdam has no published start windows: derived from the ticket's groups.
    aioclient_mock.get(
        f"{API_BASE}/tickets/9000/starting-groups",
        json={"success": True, "data": {"currentStartingGroup": 24, "groups": [
            {"id": 24, "name": "Startgruppe 24", "time": "10:00", "availableSlots": 0},
            {"id": 20, "name": "Startgruppe 20", "time": "09:20", "availableSlots": 12},
            {"id": 30, "name": "Startgruppe 30", "time": "11:00", "availableSlots": 3},
        ]}},
    )
    # Mannheim: groups not reachable, window stays unknown.
    aioclient_mock.get(f"{API_BASE}/tickets/9001/starting-groups", status=404, text="not found")


def _login_entry(hass: HomeAssistant, **extra) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="4711",
        title="Mammutmarsch (erika@example.com)",
        data={
            CONF_EMAIL: "erika@example.com",
            CONF_USER_ID: 4711,
            CONF_REFRESH_TOKEN: "rt-1",
            CONF_LOCALE: "de",
            **extra,
        },
    )
    entry.add_to_hass(hass)
    return entry


def _calls(aioclient_mock: AiohttpClientMocker, url: str) -> list:
    return [c for c in aioclient_mock.mock_calls if str(c[1]) == url]


def _reauth_flows(hass: HomeAssistant) -> list:
    return [f for f in hass.config_entries.flow.async_progress() if f["context"]["source"] == "reauth"]


@pytest.fixture(autouse=True)
def _today(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(TODAY)


async def test_public_flow(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock_public(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.mammutmarsch.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_LOCALE: "de"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Mammutmarsch"
    assert result["data"] == {CONF_LOCALE: "de"}
    assert result["result"].unique_id == "public"
    # x-locale header is always sent.
    assert aioclient_mock.mock_calls[0][3]["x-locale"] == "de"


async def test_login_flow_stores_token_not_password(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_public(aioclient_mock)
    aioclient_mock.post(LOGIN_URL, json=_session("at-1", "rt-1"))
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch("custom_components.mammutmarsch.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_EMAIL: " erika@example.com ", CONF_PASSWORD: "secret", CONF_LOCALE: "de"},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_REFRESH_TOKEN] == "rt-1"
    assert data[CONF_USER_ID] == 4711
    assert data[CONF_EMAIL] == "erika@example.com"
    assert "secret" not in str(data)
    assert result["result"].unique_id == "4711"
    login_call = next(c for c in aioclient_mock.mock_calls if str(c[1]) == LOGIN_URL)
    assert login_call[2] == {"email": "erika@example.com", "password": "secret"}


async def test_flow_errors(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock_public(aioclient_mock)
    aioclient_mock.post(LOGIN_URL, status=401, json={"success": False})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: "erika@example.com", CONF_LOCALE: "de"}
    )
    assert result["errors"] == {"base": "incomplete_login"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_EMAIL: "erika@example.com", CONF_PASSWORD: "wrong", CONF_LOCALE: "de"},
    )
    assert result["errors"] == {"base": "invalid_auth"}
    # The password is never echoed back into the form.
    schema_defaults = {
        str(k): getattr(k, "description", None) for k in result["data_schema"].schema
    }
    assert "wrong" not in str(schema_defaults)


async def test_cannot_connect(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(EVENTS_URL, status=502, text="bad gateway")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_LOCALE: "de"})
    assert result["errors"] == {"base": "cannot_connect"}


async def test_setup_with_login(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock_public(aioclient_mock)
    _mock_login(aioclient_mock)
    entry = _login_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    # Rotated refresh token is stored, without reloading the entry.
    assert entry.data[CONF_REFRESH_TOKEN] == "rt-2"
    assert entry.state is ConfigEntryState.LOADED
    ticket_call = next(c for c in aioclient_mock.mock_calls if str(c[1]) == UPCOMING_URL)
    assert ticket_call[3]["Authorization"] == "Bearer at-2"

    next_event = hass.states.get("sensor.mammutmarsch_next_event")
    assert next_event.state == "2027-02-13"
    assert next_event.attributes["event_name"] == "Mammutmarsch Valencia"
    assert next_event.attributes["entity_picture"].startswith("https://")

    next_march = hass.states.get("sensor.mammutmarsch_next_own_march")
    assert next_march.state == "2027-02-27"
    assert next_march.attributes["starting_group"] == "Startgruppe 24"
    assert next_march.attributes["start_time"] == "10:00"
    assert hass.states.get("sensor.mammutmarsch_days_until_next_march").state == "67"
    assert hass.states.get("sensor.mammutmarsch_registrations").state == "4"
    assert hass.states.get("sensor.mammutmarsch_registrations").attributes["without_starting_group"] == 2
    assert hass.states.get("sensor.mammutmarsch_last_finish_time").state == "5:35"
    assert hass.states.get("sensor.mammutmarsch_number_of_events").state == "9"

    assert hass.states.get("calendar.mammutmarsch_events").attributes["message"].startswith(
        "Mammutmarsch Valencia"
    )
    mine = hass.states.get("calendar.mammutmarsch_my_marches")
    assert mine.attributes["message"] == "Mammutmarsch Potsdam 30 km · Startgruppe 24, 10:00"
    assert mine.attributes["location"].startswith("Neuer Lustgarten Potsdam")
    # Start window derived from the starting groups of the own ticket.
    assert "Startfenster / start windows: 09:20–11:00 (30 km)" in mine.attributes["description"]
    assert "Ticket: 30 km · Startgruppe 24, 10:00" in mine.attributes["description"]
    assert next_march.attributes["start_times"] == "09:20–11:00 (30 km)"


async def test_public_only_has_no_ticket_entities(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_public(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="public", data={CONF_LOCALE: "de"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.mammutmarsch_next_event") is not None
    assert hass.states.get("sensor.mammutmarsch_registrations") is None
    assert hass.states.get("calendar.mammutmarsch_my_marches") is None
    assert not any("tickets" in str(c[1]) for c in aioclient_mock.mock_calls)


async def test_expired_login_keeps_events_and_starts_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_public(aioclient_mock)
    aioclient_mock.post(REFRESH_URL, status=401, json={"error": "invalid"})
    entry = _login_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.mammutmarsch_next_event").state == "2027-02-13"
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    assert "tickets" in entry.runtime_data.data.errors


async def test_reauth_flow(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock_public(aioclient_mock)
    aioclient_mock.post(LOGIN_URL, json=_session("at-9", "rt-9"))
    entry = _login_entry(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    with patch("custom_components.mammutmarsch.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "new"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_REFRESH_TOKEN] == "rt-9"


async def test_empty_or_capped_event_list_fails(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    events = load("events.json")
    events["data"]["pagination"]["total"] = 35  # 9 delivered, 35 claimed
    _mock_public(aioclient_mock, events)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="public", data={CONF_LOCALE: "de"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY

    aioclient_mock.clear_requests()
    empty = {"success": True, "data": {"events": [], "pagination": {"total": 0, "hasNextPage": False}}}
    _mock_public(aioclient_mock, empty)
    entry2 = MockConfigEntry(domain=DOMAIN, unique_id="public2", data={CONF_LOCALE: "de"})
    entry2.add_to_hass(hass)
    await hass.config_entries.async_setup(entry2.entry_id)
    assert entry2.state is ConfigEntryState.SETUP_RETRY


async def test_pagination_follows_pages(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    full = load("events.json")["data"]["events"]
    page1 = {"data": {"events": full[:5], "pagination": {"total": 9, "hasNextPage": True}}}
    page2 = {"data": {"events": full[5:], "pagination": {"total": 9, "hasNextPage": False}}}
    aioclient_mock.get(EVENTS_URL, json=page1)
    aioclient_mock.get(f"{API_BASE}/events?page=2&limit=100&status=ACTIVE", json=page2)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="public", data={CONF_LOCALE: "de"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert hass.states.get("sensor.mammutmarsch_number_of_events").state == "9"


async def test_change_events_after_baseline(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    _mock_public(aioclient_mock)
    _mock_login(aioclient_mock)
    entry = _login_entry(hass)
    captured = async_capture_events(hass, EVENT_CHANGED)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert captured == []  # baseline

    upcoming = copy.deepcopy(load("tickets_upcoming.json"))
    liverpool = next(t for t in upcoming["data"]["tickets"] if "Liverpool" in t["eventName"])
    liverpool["startingGroup"] = {"name": "Startgruppe 3", "time": "07:10"}
    aioclient_mock.clear_requests()
    _mock_public(aioclient_mock)
    aioclient_mock.post(REFRESH_URL, json=_session("at-3", "rt-3"))
    aioclient_mock.get(UPCOMING_URL, json=upcoming)
    aioclient_mock.get(PAST_URL, json=load("tickets_past.json"))
    _mock_groups(aioclient_mock)

    # Nothing happens before the 12 hour default interval is over.
    freezer.tick(timedelta(hours=11))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert captured == []
    assert not any(str(c[1]) == EVENTS_URL for c in aioclient_mock.mock_calls)

    freezer.tick(timedelta(hours=2))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert [(e.data["kind"], e.data["name"], e.data["new"]) for e in captured] == [
        ("starting_group_changed", "Mammutmarsch Liverpool", "Startgruppe 3, 07:10")
    ]


async def test_websocket_and_calendar(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, hass_ws_client
) -> None:
    _mock_public(aioclient_mock)
    _mock_login(aioclient_mock)
    entry = _login_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "mammutmarsch/data"})
    msg = await client.receive_json()
    assert msg["success"]
    result = msg["result"]
    assert result["has_login"] is True
    assert len(result["events"]) == 9
    mannheim = next(e for e in result["events"] if e["name"] == "Mammutmarsch Mannheim")
    assert mannheim["ticket"]["starting_group"] == "30KM: Startgruppe 21"
    assert mannheim["start_times_complete"] is True
    assert {r["finish_time"] for r in result["results"]} == {"5:35", "6:00", "2:38", None}
    # The ticket card needs the id and every upcoming ticket.
    assert len(result["tickets"]) == 4
    assert all(isinstance(t["id"], int) and t["date"] for t in result["tickets"])
    assert "refresh_token" not in str(result)
    # Any signed-in user can call this; the entry title contains the e-mail.
    assert "erika@example.com" not in str(result)

    events = await hass.services.async_call(
        "calendar",
        "get_events",
        {"start_date_time": "2027-03-01T00:00:00", "end_date_time": "2027-03-31T00:00:00"},
        target={"entity_id": "calendar.mammutmarsch_my_marches"},
        blocking=True,
        return_response=True,
    )
    summaries = [e["summary"] for e in events["calendar.mammutmarsch_my_marches"]["events"]]
    assert summaries == ["Mammutmarsch Mannheim 30 km · 30KM: Startgruppe 21, 09:30"]


async def test_diagnostics_redacts_login(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    from custom_components.mammutmarsch.diagnostics import async_get_config_entry_diagnostics

    _mock_public(aioclient_mock)
    _mock_login(aioclient_mock)
    entry = _login_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = str(diag)
    assert "erika@example.com" not in text
    assert "rt-2" not in text
    assert "4711" not in text
    assert diag["event_count"] == 9


async def test_update_interval_in_hours(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_public(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="public", data={CONF_LOCALE: "de"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(hours=12)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    for too_low in (0, 1, 11):
        with pytest.raises(InvalidData):
            await hass.config_entries.options.async_configure(
                result["flow_id"], {CONF_UPDATE_HOURS: too_low, CONF_LOCALE: "de"}
            )
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_UPDATE_HOURS: 169, CONF_LOCALE: "de"}
        )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_UPDATE_HOURS: 24, CONF_LOCALE: "de"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    # Changed options reload the entry with the new interval.
    assert entry.runtime_data.update_interval == timedelta(hours=24)


async def test_interval_below_minimum_is_clamped(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Options written outside the form cannot undercut 12 hours."""
    _mock_public(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="public", data={CONF_LOCALE: "de"},
        options={CONF_UPDATE_HOURS: 1},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.runtime_data.update_interval == timedelta(hours=12)


def _assert_password_masked(result) -> None:
    """The password field must be a masked password input in the UI."""
    schema = result["data_schema"]
    field = next(v for k, v in schema.schema.items() if str(k) == CONF_PASSWORD)
    assert isinstance(field, TextSelector)
    assert field.config["type"] == TextSelectorType.PASSWORD
    # What the frontend actually receives.
    serialized = voluptuous_serialize.convert(schema, custom_serializer=cv.custom_serializer)
    pw = next(f for f in serialized if f["name"] == CONF_PASSWORD)
    assert pw["selector"]["text"]["type"] == "password"
    email = next((f for f in serialized if f["name"] == CONF_EMAIL), None)
    if email is not None:
        assert "password" not in str(email)


async def test_password_masked_in_user_form(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    _assert_password_masked(result)


async def test_password_masked_after_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The form shown again after a wrong password is still masked and empty."""
    _mock_public(aioclient_mock)
    aioclient_mock.post(LOGIN_URL, status=401, json={"success": False})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_EMAIL: "erika@example.com", CONF_PASSWORD: "wrong", CONF_LOCALE: "de"},
    )
    assert result["errors"] == {"base": "invalid_auth"}
    _assert_password_masked(result)
    pw_key = next(k for k in result["data_schema"].schema if str(k) == CONF_PASSWORD)
    assert (pw_key.description or {}).get("suggested_value") is None


async def test_password_masked_in_reauth_form(hass: HomeAssistant) -> None:
    entry = _login_entry(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    _assert_password_masked(result)


async def test_password_stored_only_on_request(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_public(aioclient_mock)
    aioclient_mock.post(LOGIN_URL, json=_session("at-1", "rt-1"))
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    store = next(k for k in result["data_schema"].schema if str(k) == CONF_STORE_PASSWORD)
    assert store.default() is False
    with patch("custom_components.mammutmarsch.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_EMAIL: "erika@example.com",
                CONF_PASSWORD: "secret",
                CONF_STORE_PASSWORD: True,
                CONF_LOCALE: "de",
            },
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PASSWORD] == "secret"
    assert CONF_STORE_PASSWORD not in result["data"]


async def test_stored_password_replaces_rejected_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A login elsewhere invalidated the refresh token: sign in again silently."""
    _mock_public(aioclient_mock)
    aioclient_mock.post(REFRESH_URL, status=401, json={"error": "invalid"})
    aioclient_mock.post(LOGIN_URL, json=_session("at-7", "rt-7"))
    aioclient_mock.get(UPCOMING_URL, json=load("tickets_upcoming.json"))
    aioclient_mock.get(PAST_URL, json=load("tickets_past.json"))
    _mock_groups(aioclient_mock)
    entry = _login_entry(hass, **{CONF_PASSWORD: "secret"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.mammutmarsch_registrations").state == "4"
    assert entry.runtime_data.data.errors == {}
    assert _reauth_flows(hass) == []
    assert len(_calls(aioclient_mock, REFRESH_URL)) == 1
    logins = _calls(aioclient_mock, LOGIN_URL)
    assert [c[2] for c in logins] == [{"email": "erika@example.com", "password": "secret"}]
    assert _calls(aioclient_mock, UPCOMING_URL)[0][3]["Authorization"] == "Bearer at-7"
    # New token stored, password kept for the next time.
    assert entry.data[CONF_REFRESH_TOKEN] == "rt-7"
    assert entry.data[CONF_PASSWORD] == "secret"


async def test_valid_token_does_not_use_password(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_public(aioclient_mock)
    _mock_login(aioclient_mock)
    aioclient_mock.post(LOGIN_URL, json=_session("at-7", "rt-7"))
    entry = _login_entry(hass, **{CONF_PASSWORD: "secret"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _calls(aioclient_mock, LOGIN_URL) == []
    assert entry.data[CONF_REFRESH_TOKEN] == "rt-2"
    assert entry.data[CONF_PASSWORD] == "secret"


async def test_backend_error_does_not_use_password(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Only a rejected token triggers a login, not an unreachable backend."""
    _mock_public(aioclient_mock)
    aioclient_mock.post(REFRESH_URL, status=503, text="down")
    aioclient_mock.post(LOGIN_URL, json=_session("at-7", "rt-7"))
    entry = _login_entry(hass, **{CONF_PASSWORD: "secret"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _calls(aioclient_mock, LOGIN_URL) == []
    assert _reauth_flows(hass) == []
    assert entry.runtime_data.data.errors == {"tickets": "HTTP 503 for /users/refresh-token"}


@pytest.mark.parametrize("status", [400, 401])
async def test_rejected_password_asks_once_and_leaks_nothing(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, caplog, status: int
) -> None:
    from custom_components.mammutmarsch.diagnostics import async_get_config_entry_diagnostics

    _mock_public(aioclient_mock)
    aioclient_mock.post(REFRESH_URL, status=401, json={"error": "invalid"})
    aioclient_mock.post(LOGIN_URL, status=status, text="bad login: s3cr3t-old")
    entry = _login_entry(hass, **{CONF_PASSWORD: "s3cr3t-old"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(_calls(aioclient_mock, LOGIN_URL)) == 1
    assert len(_reauth_flows(hass)) == 1
    assert "login rejected" in caplog.text
    assert "s3cr3t-old" not in str(entry.runtime_data.data.errors)
    assert "s3cr3t-old" not in str(await async_get_config_entry_diagnostics(hass, entry))
    # The mocker of the test framework is the only one allowed to know it.
    assert not any("s3cr3t-old" in r.getMessage() for r in caplog.records if "mammutmarsch" in r.name)


async def test_unknown_tickets_are_unavailable_not_zero(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory, caplog
) -> None:
    ticket_entities = (
        "sensor.mammutmarsch_registrations",
        "sensor.mammutmarsch_next_own_march",
        "sensor.mammutmarsch_days_until_next_march",
        "sensor.mammutmarsch_last_finish_time",
        "calendar.mammutmarsch_my_marches",
    )
    _mock_public(aioclient_mock)
    aioclient_mock.post(REFRESH_URL, status=401, json={"error": "invalid"})
    entry = _login_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert {hass.states.get(e).state for e in ticket_entities} == {"unavailable"}
    assert hass.states.get("sensor.mammutmarsch_number_of_events").state == "9"

    async def _next_poll() -> None:
        freezer.tick(timedelta(hours=13))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)

    # Still unknown after a second failed poll, warned only once.
    await _next_poll()
    assert hass.states.get("sensor.mammutmarsch_registrations").state == "unavailable"
    assert caplog.text.count("login rejected") == 1

    # Known once, later failures keep the last values.
    aioclient_mock.clear_requests()
    _mock_public(aioclient_mock)
    _mock_login(aioclient_mock)
    await _next_poll()
    assert hass.states.get("sensor.mammutmarsch_registrations").state == "4"
    aioclient_mock.clear_requests()
    _mock_public(aioclient_mock)
    aioclient_mock.get(UPCOMING_URL, status=401)
    aioclient_mock.post(REFRESH_URL, status=401, json={"error": "invalid"})
    await _next_poll()
    assert "tickets" in entry.runtime_data.data.errors
    assert hass.states.get("sensor.mammutmarsch_registrations").state == "4"


@pytest.mark.parametrize("source", ["reauth", "reconfigure"])
@pytest.mark.parametrize("store", [True, False])
async def test_sign_in_again_stores_or_removes_password(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, source: str, store: bool
) -> None:
    _mock_public(aioclient_mock)
    _mock_login(aioclient_mock, refresh_to="rt-10")
    aioclient_mock.post(LOGIN_URL, json=_session("at-9", "rt-9"))
    entry = _login_entry(hass, **({} if store else {CONF_PASSWORD: "old"}))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    # Home Assistant warns if a flow reloads an entry that has update listeners.
    assert not entry.update_listeners

    if source == "reauth":
        result = await entry.start_reauth_flow(hass)
    else:
        result = await entry.start_reconfigure_flow(hass)
    _assert_password_masked(result)
    field = next(k for k in result["data_schema"].schema if str(k) == CONF_STORE_PASSWORD)
    assert field.default() is (not store)  # shows the current setting
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new", CONF_STORE_PASSWORD: store}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == f"{source}_successful"
    await hass.async_block_till_done()
    assert entry.data.get(CONF_PASSWORD) == ("new" if store else None)
    # Reloaded: a new coordinator used the new token.
    assert entry.runtime_data is not coordinator
    assert _calls(aioclient_mock, REFRESH_URL)[-1][2] == {"refreshToken": "rt-9"}


async def test_reconfigure_without_account(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="public", data={CONF_LOCALE: "de"})
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_account"


async def test_diagnostics_without_ticket_ids(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    from custom_components.mammutmarsch.diagnostics import async_get_config_entry_diagnostics

    _mock_public(aioclient_mock)
    _mock_login(aioclient_mock)
    entry = _login_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # Positive control: tickets are linked to events in the loaded data.
    ids = {e.ticket.id for e in entry.runtime_data.data.events if e.ticket}
    assert 9000 in ids

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert len(diag["events"]) == 9
    assert all("ticket" not in event for event in diag["events"])
    assert diag["tickets"]
    assert not [i for i in ids if str(i) in str(diag)]


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ({"status": 500, "text": "ticket 9000 of erika@example.com"}, "HTTP 500"),
        # aiohttp puts the full URL into the text of some errors.
        ({"exc": aiohttp.InvalidURL(f"{API_BASE}/tickets/9000/starting-groups")}, "InvalidURL"),
        ({"exc": TimeoutError()}, "TimeoutError"),
    ],
)
async def test_errors_without_ids_and_server_text(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, caplog, failure: dict, reason: str
) -> None:
    from custom_components.mammutmarsch.diagnostics import async_get_config_entry_diagnostics

    caplog.set_level(logging.DEBUG, logger="custom_components.mammutmarsch")
    _mock_public(aioclient_mock)
    # The first matching mock wins, so these override the working endpoints.
    aioclient_mock.get(f"{API_BASE}/tickets/9000/starting-groups", **failure)
    aioclient_mock.get(PAST_URL, **failure)
    _mock_login(aioclient_mock)
    entry = _login_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    client = entry.runtime_data.client
    with pytest.raises(MammutError) as err:
        await client.async_get_ticket_starting_groups(9000)
    assert reason in str(err.value)
    assert "9000" not in str(err.value)

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert reason in diag["errors"]["tickets"]
    own_log = [r.getMessage() for r in caplog.records if r.name.startswith("custom_components.mammutmarsch")]
    assert any("Ticket request failed" in line for line in own_log)
    for text in (str(diag["errors"]), *own_log):
        assert "9000" not in text
        assert "erika@example.com" not in text


async def test_ticket_id_not_in_log(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, caplog
) -> None:
    caplog.set_level(logging.DEBUG, logger="custom_components.mammutmarsch")
    _mock_public(aioclient_mock)
    aioclient_mock.get(f"{API_BASE}/tickets/9000/starting-groups", status=404, text="ticket 9000")
    _mock_login(aioclient_mock)
    entry = _login_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    own_log = [r.getMessage() for r in caplog.records if r.name.startswith("custom_components.mammutmarsch")]
    assert any("Starting groups" in line for line in own_log)
    assert not [line for line in own_log if "9000" in line]


async def test_cards_are_served(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, hass_client_no_auth
) -> None:
    from custom_components.mammutmarsch.const import CARDS

    _mock_public(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="public", data={CONF_LOCALE: "de"})
    entry.add_to_hass(hass)
    hass.config.components.add("frontend")
    with patch("custom_components.mammutmarsch.add_extra_js_url") as add_url:
        assert await hass.config_entries.async_setup(entry.entry_id)
    urls = [call.args[1] for call in add_url.call_args_list]
    assert urls == [f"/{DOMAIN}/{name}?v={version}" for name, version in CARDS.items()]
    client = await hass_client_no_auth()
    for url, name in zip(urls, CARDS, strict=True):
        response = await client.get(url)
        assert response.status == 200
        assert f'customElements.define("{name.removesuffix(".js")}"' in await response.text()
