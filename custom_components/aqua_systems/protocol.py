"""Messages exchanged with the softener's control valve.

Derived from the JavaScript of the vendor's own web portal. Key spellings vary
between firmware and message types, so lookups accept every spelling the portal
accepts. No Home Assistant imports, for the same reason as ``api.py``.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

# Requests. Configuration-writing commands exist but are deliberately absent.
CMD_START_REGENERATION = 111
CMD_REQUEST_STATUS = 112
CMD_REQUEST_DETAILS = 220
CMD_REQUEST_USAGE = 221

# Reports.
MSG_STATUS = 100
MSG_REGENERATION = 110
MSG_DIAGNOSTICS = 204
MSG_USAGE = 250
MSG_ALERT = 300

USAGE_DAYS = 30
CYCLES = {
    "0": "backwash",
    "1": "brine_draw",
    "2": "rinse",
    "3": "rapid_rinse",
    "4": "refill",
}
CYCLE_IDLE = "idle"

ALERT_KEYS = {
    "low_salt": ("Low Salt", "low-salt", "LowSalt"),
    "low_battery": ("Low Battery", "low-battery", "LowBattery"),
    "low_lithium": ("Low Lithium", "low-lithium", "LowLithium"),
    "no_draw": ("No Draw", "no-draw", "NoDraw"),
    "service_time": ("Service Alarm Time", "service-alarm-time", "ServiceAlarmTime"),
    "service_gallons": (
        "Service Alarm Gallons",
        "service-alarm-gallons",
        "ServiceAlarmGallons",
    ),
}
_USAGE_KEYS = ("Usage", "usage", "Gallons per Day", "GallonsPerDay")
_DAY = re.compile(r"^day\s*(\d+)", re.IGNORECASE)


def topic_filter(mac: str) -> str:
    """Return the topic filter covering everything about one softener."""
    return f"$aws/things/{mac}/#"


def command_topic(mac: str) -> str:
    """Return the topic commands are published to."""
    return f"$aws/things/{mac}/valvecomm/devControl"


def mac_from_topic(topic: str) -> str | None:
    """Return the softener a topic belongs to."""
    parts = topic.split("/")
    return parts[2] if len(parts) > 3 and parts[:2] == ["$aws", "things"] else None


def number(data: dict[str, Any], *keys: str) -> float | None:
    """Return the first finite number found under any of the keys."""
    for key in keys:
        value = data.get(key)
        if value is None or isinstance(value, bool):
            continue
        try:
            result = float(value)
        except TypeError, ValueError:
            continue
        if math.isfinite(result):
            return result
    return None


def _flag(data: dict[str, Any], keys: tuple[str, ...]) -> bool | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, bool):
            return value
        if value in (0, 1):
            return bool(value)
    return None


def _command(data: dict[str, Any]) -> int | None:
    value = number(data, "command", "Command")
    return None if value is None else int(value)


@dataclass
class SoftenerState:
    """Everything known about one softener. ``None`` means not reported yet."""

    mac: str
    info: dict[str, Any] = field(default_factory=dict)
    status: str | None = None

    flow_rate: float | None = None  # gal/min
    remaining_capacity: float | None = None  # gal
    max_capacity: float | None = None  # gal
    days_remaining: float | None = None  # until the day override forces a regen
    rssi: float | None = None

    regenerating: bool | None = None
    cycle: str | None = None
    regeneration_remaining: float | None = None  # unit not confirmed

    days_since_regeneration: float | None = None
    error_count: float | None = None
    peak_flow: float | None = None  # gal/min
    last_error: str | None = None
    alerts: dict[str, bool] = field(default_factory=dict)

    average_daily_usage: float | None = None  # gal
    peak_daily_usage: float | None = None  # gal

    @property
    def used_since_regeneration(self) -> float | None:
        """Return gallons used since the last regeneration.

        This equals the valve's own "Volume Since Regen", but updates live.
        """
        if self.max_capacity is None or self.remaining_capacity is None:
            return None
        return max(self.max_capacity - self.remaining_capacity, 0)

    def apply_shadow(self, shadow: dict[str, Any]) -> bool:
        """Apply a device shadow, from either the API or an MQTT shadow topic."""
        document = shadow.get("shadowData", shadow)
        if isinstance(document, str):
            try:
                document = json.loads(document)
            except ValueError:
                return False
        state = document.get("state") if isinstance(document, dict) else None
        reported = state.get("reported") if isinstance(state, dict) else None
        if not isinstance(reported, dict):
            return False
        # A shadow can be old, so it says nothing about a regeneration running now.
        self._apply_status(reported)
        self._apply_alerts(reported)
        return True

    def apply_message(self, data: dict[str, Any]) -> int | None:
        """Apply a report from the valve, returning its command number."""
        command = _command(data)
        if command == MSG_STATUS:
            self._apply_status(data)
            self._apply_alerts(data)
            self.regenerating = False
            self.cycle = CYCLE_IDLE
            self.regeneration_remaining = None
        elif command == MSG_REGENERATION:
            self.regenerating = True
            cycle = number(data, "current-cycle", "Current Cycle")
            self.cycle = None if cycle is None else CYCLES.get(str(int(cycle)))
            self.regeneration_remaining = number(
                data, "total-remain", "Total Remaining"
            )
        elif command == MSG_DIAGNOSTICS:
            self._apply_diagnostics(data)
        elif command == MSG_ALERT:
            self._apply_alerts(data)
            self._apply_error(data)
        return command

    def apply_usage(self, chunks: list[dict[str, Any]]) -> None:
        """Apply a complete set of usage messages."""
        days = parse_usage(chunks)
        # Day 0 is today, so still incomplete. Like the portal, skip unused days.
        used = [gallons for day, gallons in days.items() if day > 0 and gallons > 0]
        if used:
            self.average_daily_usage = sum(used) / len(used)
            self.peak_daily_usage = max(used)

    def clear_live(self) -> None:
        """Forget what only the live connection can tell us."""
        self.regenerating = None
        self.cycle = None
        self.regeneration_remaining = None

    def _apply_status(self, data: dict[str, Any]) -> None:
        flow = number(data, "current-flow", "flow", "Flow Rate")
        if flow is not None:
            self.flow_rate = flow / 10  # reported in tenths
        for attribute, keys in (
            (
                "remaining_capacity",
                ("cap-remain", "remaining-capacity", "Remaining Capacity"),
            ),
            ("max_capacity", ("cap-max", "max-capacity", "Max Capacity")),
            ("days_remaining", ("day-remain",)),
            ("rssi", ("rssi", "signal", "wifi")),
        ):
            value = number(data, *keys)
            if value is not None:
                setattr(self, attribute, value)

    def _apply_alerts(self, data: dict[str, Any]) -> None:
        for name, keys in ALERT_KEYS.items():
            value = _flag(data, keys)
            if value is not None:
                self.alerts[name] = value

    def _apply_error(self, data: dict[str, Any]) -> None:
        code = number(data, "Error Number", "error-number", "ErrorNumber")
        if not code:
            return
        description = next(
            (
                data[key]
                for key in (
                    "Error Description",
                    "error-description",
                    "ErrorDescription",
                )
                if data.get(key)
            ),
            None,
        )
        self.last_error = str(description or f"Error {int(code)}")[:255]

    def _apply_diagnostics(self, data: dict[str, Any]) -> None:
        for key in ("Diagnostic-Information", "DiagnosticInformation"):
            if isinstance(data.get(key), dict):
                data = data[key]
                break
        days = number(data, "Days Since Regen")
        if days is not None:
            self.days_since_regeneration = days
        count = number(data, "Error Count", "error-count", "Errors")
        if count is None and isinstance(data.get("Error Log"), list):
            count = len(data["Error Log"])
        if count is not None:
            self.error_count = count
        for key in ("Max Flow", "max-flow", "Recent Max Flow", "recent-max-flow"):
            value = data.get(key)
            values = value if isinstance(value, list) else [value]
            flows = [f for v in values if (f := number({"v": v}, "v")) is not None]
            if flows:
                self.peak_flow = max(flows)
                break


def usage_remaining(chunk: dict[str, Any]) -> float | None:
    """Return how many usage messages are still to come, including this one."""
    return number(
        chunk,
        "remainingLength",
        "remaining",
        "remaining_length",
        "Remaining Length",
        "RemainingLength",
    )


def parse_usage(chunks: list[dict[str, Any]]) -> dict[int, float]:
    """Return gallons used keyed by days ago, where 0 is today."""
    days: dict[int, float] = {}

    def add(day: int, entry: Any) -> None:
        source = entry if isinstance(entry, dict) else {"Usage": entry}
        gallons = number(source, *_USAGE_KEYS)
        if gallons is not None and 0 <= day < USAGE_DAYS:
            days[day] = max(days.get(day, 0), gallons)

    for original in chunks:
        chunk = original
        if isinstance(chunk.get("payload"), str):
            try:
                inner = json.loads(chunk["payload"])
            except ValueError:
                inner = None
            if isinstance(inner, dict):
                chunk = {**chunk, **inner}
        for container in (chunk, chunk.get("data")):
            if not isinstance(container, dict):
                continue
            for key in ("usage", "Usage", "daily", "Daily"):
                if isinstance(container.get(key), list):
                    for day, entry in enumerate(container[key]):
                        add(day, entry)
                    break
        for key, entry in chunk.items():
            if (match := _DAY.match(key)) and isinstance(entry, dict):
                add(int(match[1]), entry)
    return days
