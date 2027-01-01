# Aqua Systems Water Softener for Home Assistant

A custom integration for Aqua Systems Wi-Fi water softeners: the ones that work
with the "Aqua Systems WiFi" app and <https://wifi.ilovemywater.com>.

Unofficial, and not affiliated with Aqua Systems. It uses the same undocumented
cloud API as the web portal, so a change on their side can break it.

> **Status: early.** Login, flow rate, capacity, usage and diagnostics have been checked
> against a real Smart Choice GenII. A running regeneration, alerts and the start button
> have not; those follow the portal's JavaScript.

## Entities

| Entity | Notes |
|---|---|
| Flow rate, remaining capacity, maximum capacity | Polled every 5 minutes, and live over MQTT |
| Water used since regeneration | Can be added to the Energy dashboard as a water source |
| Days until forced regeneration | Counts down the softener's day override. It is not an estimate of when capacity runs out |
| Days since regeneration | Requested every 6 hours |
| Average and peak daily usage | Up to 29 days, requested every 6 hours; days with no use are excluded, as in the portal |
| Regeneration, regeneration cycle | Live only, so unknown while the live connection is down |
| Low salt, brine draw, service due, battery | See below |
| Recent peak flow, error count, last error, Wi-Fi signal, cloud connection | Diagnostic |
| Regeneration remaining | Disabled by default; its unit is unconfirmed |
| Start regeneration | Disabled by default; runs a real cycle that uses water and salt |

The softener reports low salt as a yes/no alert, not a level. Alerts arrive as
events, so they read "unknown" until the first one, and the last value is restored
after a restart. It isn't yet known whether the softener sends an event when an
alert clears.

The integration never changes the softener's settings.

## Installation

In Home Assistant 2026.11 or later, go to **Settings > Marketplace** and add
`dwradcliffe/ha-aqua-systems-water-softener` as a custom repository (type:
Integration). In older versions, do the same in HACS. Install it, then restart Home
Assistant. Or copy `custom_components/aqua_systems` into your
`config/custom_components` directory and restart.

Then go to **Settings > Devices & services > Add integration**, choose **Aqua Systems
Water Softener**, and enter your portal login. Home Assistant stores the password,
because the portal's login expires and has to be renewed.

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

To see what the cloud returns for your account, with account details redacted:

```sh
uv run python scripts/probe.py          # API only
uv run python scripts/probe.py --live   # also request and print live reports
```

It prompts for your login, or reads `AQUA_EMAIL` and `AQUA_PASSWORD`. Redaction is by
known field name, so check the output before sharing it.

## License

The code is under the [MIT license](LICENSE). The Aqua Systems name and logo belong to
Aqua Systems; they are used here only to identify the product, and the license does not
cover them.
