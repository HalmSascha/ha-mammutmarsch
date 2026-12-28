"""Client for the mammutmarsch.de backend."""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Any

import aiohttp

from .const import API_BASE, MAX_PAGES, PAGE_LIMIT

_LOGGER = logging.getLogger(__name__)
TIMEOUT = aiohttp.ClientTimeout(total=30)


class MammutError(Exception):
    """Backend not reachable or answered with an unexpected payload."""


class MammutAuthError(MammutError):
    """Login data or refresh token rejected."""


def _headers(locale: str, token: str | None = None) -> dict[str, str]:
    headers = {"x-locale": locale, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


async def _request(
    session: aiohttp.ClientSession,
    method: str,
    path: str,
    locale: str,
    token: str | None = None,
    json: dict[str, Any] | None = None,
) -> Any:
    # Error texts end up in the log and in diagnostics. Ids in the path, answers
    # of the server and the text of aiohttp errors (can hold the URL) stay out.
    endpoint = re.sub(r"/\d+(?=/|$)", "/<id>", path.split("?")[0])
    try:
        async with session.request(
            method,
            f"{API_BASE}{path}",
            headers=_headers(locale, token),
            json=json,
            timeout=TIMEOUT,
        ) as resp:
            if resp.status in (401, 403):
                raise MammutAuthError(f"HTTP {resp.status} for {endpoint}")
            if resp.status >= 400:
                raise MammutError(f"HTTP {resp.status} for {endpoint}")
            return await resp.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        raise MammutError(f"{type(err).__name__} for {endpoint}") from err


def _session_tokens(payload: Any) -> tuple[str, str]:
    session = payload.get("session") if isinstance(payload, dict) else None
    if not isinstance(session, dict):
        raise MammutAuthError("No session in response")
    access, refresh = session.get("accessToken"), session.get("refreshToken")
    if not access or not refresh:
        raise MammutAuthError("Session without tokens")
    return access, refresh


async def async_login(
    session: aiohttp.ClientSession, email: str, password: str, locale: str
) -> dict[str, Any]:
    """Log in once. Returns access token, refresh token and user id."""
    try:
        payload = await _request(
            session,
            "POST",
            "/users/login",
            locale,
            json={"email": email, "password": password},
        )
    except MammutError as err:
        # The backend answers wrong credentials with 400 or 401.
        if "HTTP 400" in str(err):
            raise MammutAuthError(str(err)) from err
        raise
    access, refresh = _session_tokens(payload)
    user = payload.get("user") or {}
    return {"access_token": access, "refresh_token": refresh, "user_id": user.get("id")}


async def async_paginate(
    fetch: Callable[[int], Any], key: str
) -> list[dict[str, Any]]:
    """Fetch all pages and check the count against pagination.total.

    The backend caps page sizes silently, so a single large page is not proof
    of completeness.
    """
    items: list[dict[str, Any]] = []
    total: int | None = None
    for page in range(1, MAX_PAGES + 1):
        payload = await fetch(page)
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict) or not isinstance(data.get(key), list):
            raise MammutError(f"Unexpected payload, no data.{key}")
        items.extend(data[key])
        pagination = data.get("pagination") or {}
        total = pagination.get("total", total)
        if not pagination.get("hasNextPage") or not data[key]:
            break
    if total is not None and len(items) != total:
        raise MammutError(f"Got {len(items)} {key}, API reports {total}")
    return items


class MammutClient:
    """Public event list plus, with a refresh token, the user's tickets."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        locale: str,
        refresh_token: str | None = None,
        on_refresh_token: Callable[[str], None] | None = None,
        email: str | None = None,
        password: str | None = None,
    ) -> None:
        self._session = session
        self.locale = locale
        self.refresh_token = refresh_token
        self._access_token: str | None = None
        self._on_refresh_token = on_refresh_token
        self._email = email
        self._password = password
        self._lock = asyncio.Lock()

    @property
    def has_login(self) -> bool:
        return bool(self.refresh_token)

    def set_access_token(self, token: str) -> None:
        self._access_token = token

    async def async_get_events(self) -> list[dict[str, Any]]:
        return await async_paginate(
            lambda page: _request(
                self._session,
                "GET",
                f"/events?page={page}&limit={PAGE_LIMIT}&status=ACTIVE",
                self.locale,
            ),
            "events",
        )

    async def _renew_session(self) -> None:
        """New access token: refresh token first, then the stored password.

        Every password login to the account, e.g. on another device, makes the
        backend reject the refresh tokens issued before it.
        """
        try:
            await self._refresh()
        except MammutAuthError as err:
            if not (self._email and self._password):
                raise
            _LOGGER.debug("Refresh token rejected (%s), signing in again", err)
            login = await async_login(
                self._session, self._email, self._password, self.locale
            )
            self._store_session(login["access_token"], login["refresh_token"])

    async def _refresh(self) -> None:
        if not self.refresh_token:
            raise MammutAuthError("No refresh token")
        payload = await _request(
            self._session,
            "POST",
            "/users/refresh-token",
            self.locale,
            json={"refreshToken": self.refresh_token},
        )
        self._store_session(*_session_tokens(payload))

    def _store_session(self, access: str, refresh: str) -> None:
        self._access_token = access
        # The backend rotates refresh tokens, so the new one must be stored.
        if refresh != self.refresh_token:
            self.refresh_token = refresh
            if self._on_refresh_token:
                self._on_refresh_token(refresh)

    async def _authed_get(self, path: str) -> Any:
        async with self._lock:
            if not self._access_token:
                await self._renew_session()
        try:
            return await _request(self._session, "GET", path, self.locale, self._access_token)
        except MammutAuthError:
            async with self._lock:
                await self._renew_session()
            return await _request(self._session, "GET", path, self.locale, self._access_token)

    async def async_get_ticket_starting_groups(self, ticket_id: int) -> Any:
        """Starting groups the ticket can choose from (read only)."""
        return await self._authed_get(f"/tickets/{ticket_id}/starting-groups")

    async def async_get_tickets(self, when: str) -> list[dict[str, Any]]:
        """when: 'upcomingOnly' or 'pastOnly'."""
        return await async_paginate(
            lambda page: self._authed_get(
                f"/tickets/?page={page}&limit={PAGE_LIMIT}&{when}=true"
            ),
            "tickets",
        )
