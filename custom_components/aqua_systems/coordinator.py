"""Coordinator combining the polled and live state of each softener."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.ssl import get_default_context

from .api import AquaSystemsAuthError, AquaSystemsClient, AquaSystemsError
from .const import (
    DETAILS_INTERVAL,
    DOMAIN,
    LIVE_STALE_AFTER,
    POLL_INTERVAL,
    USAGE_SETTLE_SECONDS,
)
from .live import LiveConnection
from .protocol import (
    CMD_REQUEST_DETAILS,
    CMD_REQUEST_STATUS,
    CMD_REQUEST_USAGE,
    CMD_START_REGENERATION,
    MSG_DIAGNOSTICS,
    MSG_REGENERATION,
    MSG_STATUS,
    MSG_USAGE,
    USAGE_DAYS,
    SoftenerState,
    usage_remaining,
)

_LOGGER = logging.getLogger(__name__)

type AquaSystemsConfigEntry = ConfigEntry[AquaSystemsCoordinator]


class AquaSystemsCoordinator(DataUpdateCoordinator[dict[str, SoftenerState]]):
    """Polls the cloud and applies live updates in between."""

    config_entry: AquaSystemsConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: AquaSystemsConfigEntry,
        client: AquaSystemsClient,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=POLL_INTERVAL,
        )
        self._client = client
        self._states: dict[str, SoftenerState] = {}
        self._last_live: dict[str, datetime] = {}
        self._last_details: datetime | None = None
        self._usage: dict[str, list[dict[str, Any]]] = {}
        self._usage_timers: dict[str, CALLBACK_TYPE] = {}
        self.live: LiveConnection | None = None
        # Latest raw payloads, kept only for the diagnostics download.
        self.raw: dict[str, dict[str, Any]] = {}

    async def _async_update_data(self) -> dict[str, SoftenerState]:
        try:
            devices = await self._client.get_devices()
            macs = [device["macAddress"].strip() for device in devices]
            for mac, device in zip(macs, devices, strict=True):
                state = self._states.setdefault(mac, SoftenerState(mac))
                state.info = device
                state.status = str(device.get("status") or "").lower() or state.status
                shadow = await self._client.get_shadow(mac)
                self.raw.setdefault(mac, {})["shadow"] = shadow
                # Live data is fresher than the shadow while it is flowing.
                if not self._is_live(mac):
                    state.apply_shadow(shadow)
            if macs:
                for mac, status in (await self._client.get_statuses(macs)).items():
                    if mac in self._states:
                        self._states[mac].status = status
        except AquaSystemsAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except AquaSystemsError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._request_reports()
        return {mac: self._states[mac] for mac in macs}

    async def async_start_live(self) -> None:
        """Open the live connection in the background."""
        if not self.data:
            return
        self.live = LiveConnection(
            self._client,
            await self.hass.async_add_executor_job(get_default_context),
            list(self.data),
            self._handle_message,
            self._handle_connection,
        )
        self.config_entry.async_create_background_task(
            self.hass, self.live.run(), f"{DOMAIN} live connection"
        )

    @callback
    def async_stop(self) -> None:
        """Cancel outstanding timers."""
        for cancel in self._usage_timers.values():
            cancel()
        self._usage_timers.clear()

    @property
    def live_connected(self) -> bool:
        """Return whether commands can be sent."""
        return self.live is not None and self.live.connected

    def start_regeneration(self, mac: str) -> bool:
        """Start a regeneration, returning whether the command was sent."""
        return self.live is not None and self.live.publish(
            mac, {"command": CMD_START_REGENERATION}
        )

    def _is_live(self, mac: str) -> bool:
        last = self._last_live.get(mac)
        return (
            self.live_connected
            and last is not None
            and dt_util.utcnow() - last < LIVE_STALE_AFTER
        )

    def _request_reports(self) -> None:
        """Ask the valves for anything that is due. These are all reads."""
        if self.live is None or not self.live.connected:
            return
        now = dt_util.utcnow()
        details_due = (
            self._last_details is None or now - self._last_details >= DETAILS_INTERVAL
        )
        for mac in self._states:
            if not self._is_live(mac):
                self.live.publish(mac, {"command": CMD_REQUEST_STATUS})
            if details_due:
                self.live.publish(mac, {"command": CMD_REQUEST_DETAILS})
        if details_due:
            self._last_details = now

    @callback
    def _handle_connection(self, connected: bool) -> None:
        _LOGGER.debug("Live connection %s", "up" if connected else "down")
        self._last_live.clear()
        if connected:
            self._request_reports()
        else:
            for state in self._states.values():
                state.clear_live()
        self.async_update_listeners()

    @callback
    def _handle_message(self, mac: str, data: dict[str, Any]) -> None:
        state = self._states.get(mac)
        if state is None:
            return
        raw = self.raw.setdefault(mac, {})
        if "state" in data:
            if state.apply_shadow(data):
                raw["live_shadow"] = data
                self.async_update_listeners()
            return
        command = state.apply_message(data)
        if command is None:
            return
        raw[f"message_{command}"] = data
        if command in (MSG_STATUS, MSG_REGENERATION):
            self._last_live[mac] = dt_util.utcnow()
        elif command == MSG_DIAGNOSTICS and self.live is not None:
            # The portal waits for diagnostics before asking for usage.
            self._usage[mac] = []
            self.live.publish(
                mac, {"command": CMD_REQUEST_USAGE, "start": 0, "length": USAGE_DAYS}
            )
        elif command == MSG_USAGE:
            self._collect_usage(mac, data)
            return
        self.async_update_listeners()

    def _collect_usage(self, mac: str, data: dict[str, Any]) -> None:
        self._usage.setdefault(mac, []).append(data)
        if cancel := self._usage_timers.pop(mac, None):
            cancel()

        @callback
        def finish(_now: datetime) -> None:
            self._usage_timers.pop(mac, None)
            chunks = self._usage.pop(mac, [])
            remaining = [usage_remaining(chunk) for chunk in chunks]
            # Ignore a burst that was cut short; averages would be wrong.
            if any(left is None or left <= 1 for left in remaining):
                self._states[mac].apply_usage(chunks)
                self.raw[mac]["usage"] = chunks
                self.async_update_listeners()

        self._usage_timers[mac] = async_call_later(
            self.hass, USAGE_SETTLE_SECONDS, finish
        )
