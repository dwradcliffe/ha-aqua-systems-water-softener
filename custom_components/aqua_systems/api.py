"""Client for the (undocumented) Aqua Systems cloud API.

This module deliberately has no Home Assistant imports so that
``scripts/probe.py`` exercises the same code as the integration.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import aiohttp

BASE_URL = "https://aquasense-api-prod.azurewebsites.net"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
EXPIRY_MARGIN = timedelta(minutes=5)


class AquaSystemsError(Exception):
    """The API could not be reached or returned something unexpected."""


class AquaSystemsAuthError(AquaSystemsError):
    """The email or password was rejected."""


def _parse_expiry(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        expires = datetime.fromisoformat(value)
    except ValueError:
        return None
    return expires if expires.tzinfo else expires.replace(tzinfo=UTC)


class AquaSystemsClient:
    """Authenticated access to the cloud API."""

    def __init__(
        self, session: aiohttp.ClientSession, email: str, password: str
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._email = email
        self._password = password
        self._token: str | None = None
        self._expires: datetime | None = None
        self._login_lock = asyncio.Lock()

    async def login(self) -> None:
        """Exchange the email and password for a token."""
        self._token = None
        status, text = await self._send(
            "POST",
            "/api/Auth/login",
            {"email": self._email, "password": self._password, "rememberMe": True},
        )
        if status in (400, 401, 403):
            raise AquaSystemsAuthError("Login was rejected")
        if status >= 400:
            raise AquaSystemsError(f"Login failed with HTTP {status}")
        data = self._decode(text)
        token = data.get("token") if isinstance(data, dict) else None
        if not token:
            raise AquaSystemsAuthError("Login did not return a token")
        self._token = token
        self._expires = _parse_expiry(data.get("expiresAt"))

    async def get_devices(self) -> list[dict[str, Any]]:
        """Return the softeners on the account."""
        devices = self._as_list(await self._request("GET", "/api/Devices"), "valves")
        return [d for d in devices if str(d.get("macAddress") or "").strip()]

    async def get_statuses(self, macs: list[str]) -> dict[str, str]:
        """Return the online/offline/new status of each softener."""
        data = await self._request("POST", "/api/Devices/status/batch", macs)
        return {
            item["macAddress"]: str(item["status"]).lower()
            for item in self._as_list(data, "items")
            if item.get("success") and item.get("macAddress") and item.get("status")
        }

    async def get_shadow(self, mac: str) -> dict[str, Any]:
        """Return the last state the softener reported to the cloud."""
        data = await self._request("GET", f"/api/Devices/{quote(mac, safe='')}/shadow")
        if not isinstance(data, dict):
            raise AquaSystemsError("Unexpected shadow response")
        return data

    async def get_websocket_url(self) -> str:
        """Return a short-lived signed URL for the MQTT broker."""
        data: Any = await self._request("GET", "/api/Devices/websocket-url", raw=True)
        try:
            data = json.loads(data)
        except ValueError:
            data = data.strip()
        if isinstance(data, dict):
            data = data.get("url") or data.get("websocketUrl")
        # The URL carries credentials, so never include it in an error.
        if not isinstance(data, str) or not data.startswith("wss://"):
            raise AquaSystemsError("No websocket URL in response")
        return data

    async def _ensure_token(self, rejected: str | None = None) -> str:
        """Return a usable token, logging in when needed."""
        async with self._login_lock:
            expiring = (
                self._expires is not None
                and datetime.now(UTC) >= self._expires - EXPIRY_MARGIN
            )
            if self._token is None or self._token == rejected or expiring:
                await self.login()
            assert self._token is not None
            return self._token

    async def _request(
        self, method: str, path: str, body: Any = None, *, raw: bool = False
    ) -> Any:
        token = await self._ensure_token()
        status, text = await self._send(method, path, body, token)
        if status == 401:
            token = await self._ensure_token(rejected=token)
            status, text = await self._send(method, path, body, token)
        if status >= 400:
            raise AquaSystemsError(f"{method} request failed with HTTP {status}")
        return text if raw else self._decode(text)

    async def _send(
        self, method: str, path: str, body: Any = None, token: str | None = None
    ) -> tuple[int, str]:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            async with self._session.request(
                method,
                f"{BASE_URL}{path}",
                json=body,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
            ) as response:
                return response.status, await response.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AquaSystemsError(
                f"Cannot reach the API: {type(err).__name__}"
            ) from err

    @staticmethod
    def _decode(text: str) -> Any:
        try:
            return json.loads(text)
        except ValueError as err:
            raise AquaSystemsError("The API did not return JSON") from err

    @staticmethod
    def _as_list(data: Any, key: str) -> list[dict[str, Any]]:
        if isinstance(data, dict):
            data = data.get(key) or data.get("items")
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]
