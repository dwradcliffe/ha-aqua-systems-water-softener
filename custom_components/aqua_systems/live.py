"""Live MQTT-over-websocket connection to the vendor's AWS IoT broker."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import ssl
from collections.abc import Callable
from functools import partial
from typing import Any
from urllib.parse import urlsplit

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from .api import AquaSystemsClient, AquaSystemsError
from .protocol import command_topic, mac_from_topic, topic_filter

_LOGGER = logging.getLogger(__name__)
MAX_BACKOFF = 300


class LiveConnection:
    """Keeps one connection open for every softener on the account.

    The signed URL is only valid briefly, so paho's own reconnect cannot be
    used: each attempt fetches a new URL and builds a new client.
    """

    def __init__(
        self,
        client: AquaSystemsClient,
        ssl_context: ssl.SSLContext,
        macs: list[str],
        on_message: Callable[[str, dict[str, Any]], None],
        on_connection: Callable[[bool], None],
    ) -> None:
        """Initialize the connection."""
        self._client = client
        self._ssl_context = ssl_context
        self._macs = macs
        self._on_message = on_message
        self._on_connection = on_connection
        self._mqtt: mqtt.Client | None = None
        self.connected = False

    async def run(self) -> None:
        """Stay connected until cancelled."""
        backoff = 5
        while True:
            try:
                if await self._session():
                    backoff = 5
            except (AquaSystemsError, OSError, ValueError) as err:
                # Only the type: the message could contain the signed URL.
                _LOGGER.debug("Live connection failed: %s", type(err).__name__)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF)

    def publish(self, mac: str, payload: dict[str, Any]) -> bool:
        """Send a command, returning whether it could be sent."""
        if not self.connected or self._mqtt is None:
            return False
        result = self._mqtt.publish(command_topic(mac), json.dumps(payload))
        return result.rc == mqtt.MQTT_ERR_SUCCESS

    async def _session(self) -> bool:
        """Run one connection to completion, returning whether it was usable."""
        loop = asyncio.get_running_loop()
        closed = asyncio.Event()
        usable = False
        url = urlsplit(await self._client.get_websocket_url())
        if not url.hostname:
            raise ValueError("No host in websocket URL")

        # The portal uses this client ID prefix; the broker may insist on it.
        client = mqtt.Client(
            CallbackAPIVersion.VERSION2,
            client_id=f"aquasense-{secrets.token_hex(3)}",
            transport="websockets",
            reconnect_on_failure=False,
        )
        client.tls_set_context(self._ssl_context)
        client.ws_set_options(path=f"{url.path or '/mqtt'}?{url.query}")
        client.connect_timeout = 15

        # paho calls these on its own thread.
        def on_connect(
            _client: Any, _userdata: Any, _flags: Any, reason: Any, _props: Any
        ) -> None:
            if reason.is_failure:
                _LOGGER.debug("Broker refused the connection: %s", reason)
                loop.call_soon_threadsafe(closed.set)
                return
            client.subscribe([(topic_filter(mac), 0) for mac in self._macs])

        def on_subscribe(
            _client: Any, _userdata: Any, _mid: Any, reasons: Any, _props: Any
        ) -> None:
            if all(reason.is_failure for reason in reasons):
                _LOGGER.debug("Broker refused the subscription")
                loop.call_soon_threadsafe(closed.set)
                return
            loop.call_soon_threadsafe(ready)

        def on_disconnect(*_args: Any) -> None:
            loop.call_soon_threadsafe(closed.set)

        def on_message(_client: Any, _userdata: Any, message: Any) -> None:
            loop.call_soon_threadsafe(self._dispatch, message.topic, message.payload)

        def ready() -> None:
            nonlocal usable
            if closed.is_set():
                return
            usable = True
            self.connected = True
            self._on_connection(True)

        client.on_connect = on_connect
        client.on_subscribe = on_subscribe
        client.on_disconnect = on_disconnect
        client.on_message = on_message

        self._mqtt = client
        try:
            await loop.run_in_executor(
                None, partial(client.connect, url.hostname, url.port or 443, 30)
            )
            client.loop_start()
            await closed.wait()
        finally:
            closed.set()
            self._mqtt = None
            if self.connected:
                self.connected = False
                self._on_connection(False)
            client.disconnect()
            await loop.run_in_executor(None, client.loop_stop)
        return usable

    def _dispatch(self, topic: str, payload: bytes) -> None:
        mac = mac_from_topic(topic)
        # Our own commands come back to us, and reuse some report numbers.
        if mac is None or topic == command_topic(mac):
            return
        try:
            data = json.loads(payload)
        except ValueError:
            return
        if isinstance(data, dict):
            self._on_message(mac, data)
