"""Tests for SafetyState, TriState and per-signal freshness."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from nia.core.state import UNKNOWN, SafetyState, TriState
from nia.spec import MachineProfile, Signal, SignalType

T = TriState.TRUE
F = TriState.FALSE
U = TriState.UNKNOWN

_AND_TABLE: dict[tuple[TriState, TriState], TriState] = {
    (T, T): T,
    (T, F): F,
    (T, U): U,
    (F, T): F,
    (F, F): F,
    (F, U): F,
    (U, T): U,
    (U, F): F,
    (U, U): U,
}

_OR_TABLE: dict[tuple[TriState, TriState], TriState] = {
    (T, T): T,
    (T, F): T,
    (T, U): T,
    (F, T): T,
    (F, F): F,
    (F, U): U,
    (U, T): T,
    (U, F): U,
    (U, U): U,
}

_NOT_TABLE: dict[TriState, TriState] = {T: F, F: T, U: U}


def _profile() -> MachineProfile:
    return MachineProfile(
        profile="cell",
        version="0.1.0",
        signals={
            "x": Signal(name="x", type=SignalType.FLOAT, unit="m/s", max_age_ms=200),
            "flag": Signal(name="flag", type=SignalType.BOOL, max_age_ms=200),
            "mode": Signal(
                name="mode",
                type=SignalType.ENUM,
                values=["auto", "dry_run"],
                max_age_ms=200,
            ),
            "count": Signal(name="count", type=SignalType.INT, max_age_ms=150),
        },
        limits={"m": 1.0},
    )


def test_tristate_and_matches_kleene_table() -> None:
    for (left, right), expected in _AND_TABLE.items():
        assert (left & right) is expected


def test_tristate_or_matches_kleene_table() -> None:
    for (left, right), expected in _OR_TABLE.items():
        assert (left | right) is expected


def test_tristate_not_matches_kleene_table() -> None:
    for value, expected in _NOT_TABLE.items():
        assert (~value) is expected


def test_tristate_operators_reject_other_types() -> None:
    other: Any = True
    with pytest.raises(TypeError):
        T & other
    with pytest.raises(TypeError):
        T | other


def test_tristate_has_no_truth_value() -> None:
    with pytest.raises(TypeError, match="no truth value"):
        bool(TriState.TRUE)


def test_unknown_has_no_truth_value() -> None:
    with pytest.raises(TypeError, match="no truth value"):
        bool(UNKNOWN)


def test_fresh_reading_returns_value() -> None:
    state = SafetyState(_profile())
    state.update("x", 1.5, timestamp_ms=1000)
    assert state.get("x", now_ms=1100) == 1.5


def test_missing_signal_is_unknown() -> None:
    assert SafetyState(_profile()).get("x", now_ms=0) is UNKNOWN


def test_stale_signal_is_unknown() -> None:
    state = SafetyState(_profile())
    state.update("x", 1.5, timestamp_ms=1000)
    assert state.get("x", now_ms=1201) is UNKNOWN


def test_reading_at_max_age_is_still_valid() -> None:
    state = SafetyState(_profile())
    state.update("x", 1.5, timestamp_ms=1000)
    assert state.get("x", now_ms=1200) == 1.5


def test_future_timestamp_is_unknown() -> None:
    """A skewed clock (SIM-15) resolves conservatively."""
    state = SafetyState(_profile())
    state.update("x", 1.5, timestamp_ms=2000)
    assert state.get("x", now_ms=1000) is UNKNOWN


def test_unknown_signal_names_rejected() -> None:
    state = SafetyState(_profile())
    with pytest.raises(ValueError, match="unknown signal 'nope'"):
        state.update("nope", 1.0, timestamp_ms=0)
    with pytest.raises(ValueError, match="unknown signal 'nope'"):
        state.get("nope", now_ms=0)


def test_update_rejects_wrong_python_type() -> None:
    state = SafetyState(_profile())
    with pytest.raises(ValueError, match="expects bool"):
        state.update("flag", 1, timestamp_ms=0)
    with pytest.raises(ValueError, match="expects int"):
        state.update("count", True, timestamp_ms=0)
    with pytest.raises(ValueError, match="expects str"):
        state.update("mode", 3, timestamp_ms=0)


def test_non_finite_float_becomes_unknown() -> None:
    """Corrupted telemetry (SIM-15) is UNKNOWN, not a crash."""
    state = SafetyState(_profile())
    state.update("x", float("nan"), timestamp_ms=0)
    assert state.get("x", now_ms=0) is UNKNOWN
    state.update("x", float("inf"), timestamp_ms=0)
    assert state.get("x", now_ms=0) is UNKNOWN


def test_enum_value_outside_profile_becomes_unknown() -> None:
    state = SafetyState(_profile())
    state.update("mode", "hyperdrive", timestamp_ms=0)
    assert state.get("mode", now_ms=0) is UNKNOWN


def test_int_accepted_for_float_signal() -> None:
    state = SafetyState(_profile())
    state.update("x", 2, timestamp_ms=0)
    assert state.get("x", now_ms=0) == 2.0


@settings(derandomize=True)
@given(
    max_age_ms=st.integers(min_value=1, max_value=60000),
    over_ms=st.integers(min_value=1, max_value=3_600_000),
    value=st.floats(min_value=-1000.0, max_value=1000.0),
)
def test_stale_signal_becomes_unknown(max_age_ms: int, over_ms: int, value: float) -> None:
    profile = MachineProfile(
        profile="cell",
        version="0.1.0",
        signals={"x": Signal(name="x", type=SignalType.FLOAT, max_age_ms=max_age_ms)},
    )
    state = SafetyState(profile)
    state.update("x", value, timestamp_ms=10_000)
    assert state.get("x", now_ms=10_000 + max_age_ms + over_ms) is UNKNOWN


# ---- hardening added in M1.1 -------------------------------------------------


def test_out_of_order_update_is_ignored_and_counted() -> None:
    state = SafetyState(_profile_for_hardening())
    state.update("x", 2.0, timestamp_ms=1000)
    state.update("x", 9.0, timestamp_ms=500)
    assert state.get("x", 1100) == 2.0
    assert state.rejected_counts == {"x": 1}


def test_non_strict_wrong_type_stores_unknown_and_counts_fault() -> None:
    state = SafetyState(_profile_for_hardening(), strict=False)
    state.update("x", "oops", timestamp_ms=1000)
    assert state.get("x", 1100) is UNKNOWN
    assert state.fault_counts == {"x": 1}
    assert "expects float" in state.last_error["x"]
    state.update("nope", 1.0, timestamp_ms=1000)  # unknown signal: counted, no crash
    assert state.fault_counts["nope"] == 1


def test_strict_mode_still_raises() -> None:
    state = SafetyState(_profile_for_hardening())
    with pytest.raises(ValueError, match="expects float"):
        state.update("x", "oops", timestamp_ms=1000)


def _profile_for_hardening() -> MachineProfile:
    return MachineProfile(
        profile="h", version="0.1.0",
        signals={"x": Signal(name="x", type=SignalType.FLOAT, max_age_ms=200)},
    )
