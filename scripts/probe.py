"""Show what the Aqua Systems cloud returns for your account, redacted.

    uv run python scripts/probe.py           # API only; sends nothing to the valve
    uv run python scripts/probe.py --live    # also listen on MQTT for 60 seconds

--live asks the valve to report its status, details and usage, as the web portal
does when you open it. It never changes settings or starts a regeneration.

Set AQUA_EMAIL and AQUA_PASSWORD (for example with ``op run``), or be prompted.
"""

import argparse
import asyncio
import getpass
import json
import os
import ssl
import sys
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from homeassistant.components.diagnostics import async_redact_data  # noqa: E402

from custom_components.aqua_systems.api import (  # noqa: E402
    AquaSystemsClient,
    AquaSystemsError,
)
from custom_components.aqua_systems.diagnostics import TO_REDACT  # noqa: E402
from custom_components.aqua_systems.live import LiveConnection  # noqa: E402
from custom_components.aqua_systems.protocol import (  # noqa: E402
    CMD_REQUEST_DETAILS,
    CMD_REQUEST_STATUS,
    CMD_REQUEST_USAGE,
    USAGE_DAYS,
)


def show(title: str, data: object, macs: list[str]) -> None:
    """Print redacted JSON."""
    text = json.dumps(async_redact_data(data, TO_REDACT), indent=2)
    for mac in macs:
        text = text.replace(mac, "**MAC**")
    print(f"\n=== {title}\n{text}", flush=True)


async def main(email: str, password: str, live: bool) -> None:
    """Run the probe."""
    async with aiohttp.ClientSession() as session:
        client = AquaSystemsClient(session, email, password)
        devices = await client.get_devices()
        macs = [device["macAddress"].strip() for device in devices]
        show("devices", devices, macs)
        show("statuses", list((await client.get_statuses(macs)).values()), macs)
        for mac in macs:
            show("shadow", await client.get_shadow(mac), macs)
        if not live or not macs:
            return

        def connected(up: bool) -> None:
            print(f"\n=== live connection {'up' if up else 'down'}", flush=True)
            if up:
                for mac in macs:
                    connection.publish(mac, {"command": CMD_REQUEST_STATUS})
                    connection.publish(mac, {"command": CMD_REQUEST_DETAILS})
                    connection.publish(
                        mac,
                        {
                            "command": CMD_REQUEST_USAGE,
                            "start": 0,
                            "length": USAGE_DAYS,
                        },
                    )

        connection = LiveConnection(
            client,
            ssl.create_default_context(),
            macs,
            lambda _mac, data: show("message", data, macs),
            connected,
        )
        try:
            async with asyncio.timeout(60):
                await connection.run()
        except TimeoutError:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    login = (
        os.environ.get("AQUA_EMAIL") or input("Email: "),
        os.environ.get("AQUA_PASSWORD") or getpass.getpass(),
    )
    try:
        asyncio.run(main(*login, args.live))
    except AquaSystemsError as err:
        sys.exit(f"Failed: {err}")
