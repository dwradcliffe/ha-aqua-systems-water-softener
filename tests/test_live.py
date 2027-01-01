"""Tests for the live connection, using a fake paho client."""

import asyncio
import json
from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.aqua_systems.live import LiveConnection

from .conftest import MAC

URL = "wss://broker.example/mqtt?X-Amz-Signature=abc"
OK = Mock(is_failure=False)
REFUSED = Mock(is_failure=True)


@pytest.fixture
def paho():
    with patch("custom_components.aqua_systems.live.mqtt.Client") as factory:
        client = factory.return_value
        client.publish.return_value.rc = 0
        yield client


def make(messages, states):
    return LiveConnection(
        Mock(get_websocket_url=AsyncMock(return_value=URL)),
        Mock(),
        [MAC],
        lambda mac, data: messages.append((mac, data)),
        states.append,
    )


async def test_session(paho):
    messages, states = [], []
    connection = make(messages, states)
    assert not connection.publish(MAC, {"command": 112})
    paho.loop_start.side_effect = lambda: paho.on_connect(None, None, None, OK, None)
    paho.subscribe.side_effect = lambda _t: paho.on_subscribe(None, None, 1, [OK], None)

    task = asyncio.create_task(connection._session())
    async with asyncio.timeout(2):
        while not connection.connected:  # noqa: ASYNC110
            await asyncio.sleep(0)
    assert paho.connect.call_args.args[:2] == ("broker.example", 443)
    assert paho.ws_set_options.call_args.kwargs["path"] == "/mqtt?X-Amz-Signature=abc"
    assert connection.publish(MAC, {"command": 112})

    for topic, payload in (
        (f"$aws/things/{MAC}/valvecomm/devControl", b'{"command": 208}'),
        (f"$aws/things/{MAC}/valvecomm/status", b"not json"),
        (f"$aws/things/{MAC}/valvecomm/status", json.dumps({"command": 100}).encode()),
    ):
        paho.on_message(None, None, Mock(topic=topic, payload=payload))
    await asyncio.sleep(0)
    assert messages == [(MAC, {"command": 100})]

    paho.on_disconnect()
    assert await task
    assert states == [True, False]
    paho.loop_stop.assert_called_once()


async def test_refused(paho):
    states = []
    connection = make([], states)
    paho.loop_start.side_effect = lambda: paho.on_connect(
        None, None, None, REFUSED, None
    )
    assert not await connection._session()
    assert states == []


async def test_run_survives_errors_and_cancels(paho):
    connection = make([], [])
    paho.connect.side_effect = OSError
    with patch(
        "custom_components.aqua_systems.live.asyncio.sleep",
        AsyncMock(side_effect=[None, None, asyncio.CancelledError]),
    ) as sleep:
        with pytest.raises(asyncio.CancelledError):
            await connection.run()
    assert [call.args[0] for call in sleep.call_args_list] == [5, 10, 20]
