"""Tests for message parsing."""

from custom_components.aqua_systems.protocol import (
    SoftenerState,
    mac_from_topic,
    parse_usage,
)

from .conftest import MAC, SHADOW


def test_shadow():
    state = SoftenerState(MAC)
    assert state.apply_shadow(SHADOW)
    assert state.flow_rate == 2.5
    assert state.remaining_capacity == 1200
    assert state.days_remaining == 3
    assert state.regenerating is None


def test_malformed_shadow():
    state = SoftenerState(MAC)
    for bad in ({}, {"shadowData": None}, {"shadowData": "nope"}, {"state": []}):
        assert not state.apply_shadow(bad)


def test_regeneration_then_status():
    state = SoftenerState(MAC)
    state.apply_message({"command": 110, "current-cycle": 1, "total-remain": 40})
    assert (state.regenerating, state.cycle) == (True, "brine_draw")
    state.apply_message({"command": 110, "current-cycle": 9})
    assert (state.regenerating, state.cycle) == (True, None)
    state.apply_message({"Command": "100", "current-flow": 0})
    assert (state.regenerating, state.cycle) == (False, "idle")


def test_alert_and_error():
    state = SoftenerState(MAC)
    state.apply_message(
        {
            "command": 300,
            "Low Salt": True,
            "No Draw": False,
            "Error Number": 4,
            "Error Description": "Motor stall",
        }
    )
    assert state.alerts == {"low_salt": True, "no_draw": False}
    assert state.last_error == "Motor stall"


def test_diagnostics():
    state = SoftenerState(MAC)
    state.apply_message(
        {
            "command": 204,
            "Diagnostic-Information": {"Error Log": [1, 2], "Max Flow": [3, 7.5, None]},
        }
    )
    assert (state.error_count, state.peak_flow) == (2, 7.5)


def test_usage():
    chunks = [
        {"command": 250, "remaining": 2, "Day 0": {"Usage": 999}},
        {
            "command": 250,
            "remaining": 1,
            "Day 1": {"Usage": 100},
            "Day 2": {"Usage": 0},
        },
        {"command": 250, "payload": '{"Day 3": {"Gallons per Day": "300"}}'},
    ]
    assert parse_usage(chunks) == {0: 999, 1: 100, 2: 0, 3: 300}
    state = SoftenerState(MAC)
    state.apply_usage(chunks)
    assert (state.average_daily_usage, state.peak_daily_usage) == (200, 300)


def test_real_valve_figures_agree():
    """Values captured from a Smart Choice GenII."""
    state = SoftenerState(MAC)
    state.apply_message(
        {"command": 100, "current-flow": 0, "cap-max": 923, "cap-remain": 234}
    )
    state.apply_message(
        {
            "command": 204,
            "Diagnostic-Information": {
                "Days Since Regen": 5,
                "Volume Since Regen": 689,
                "Max Flow": [4.0, 4.7, 4.5, 4.0, 5.2, 4.9, 4.6],
                "Error Log": [],
            },
        }
    )
    assert state.used_since_regeneration == 689
    assert state.days_since_regeneration == 5
    assert (state.peak_flow, state.error_count) == (5.2, 0)
    days = parse_usage(
        [
            {
                "command": 250,
                "Remaining Length": 30 - day,
                f"Day {day}": {"Usage": gallons, "Flags": "R" if day == 5 else ""},
            }
            for day, gallons in enumerate([12, 99, 95, 92, 287, 104])
        ]
    )
    assert sum(days.values()) == 689


def test_topics():
    assert mac_from_topic(f"$aws/things/{MAC}/valvecomm/x") == MAC
    assert mac_from_topic("other/topic") is None
