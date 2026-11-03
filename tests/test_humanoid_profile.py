"""The humanoid_motivo profile loads and its rules decide as intended on synthetic signals.
No Motivo needed: this is the rule shape, not a measurement."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nia.core.pack import load_pack
from nia.core.state import SafetyState
from nia.spec import Outcome

ROOT = Path(__file__).resolve().parents[1]
NOMINAL: dict[str, Any] = {
    "mode": "active", "torso_height_m": 0.95, "torso_tilt_deg": 5.0, "com_speed_mps": 0.8,
    "joint_speed_max_rps": 3.0, "cmd_norm": 4.0, "person_zone_active": False,
    "stop_margin_m": 5.0, "obs_age_ms": 0,
}


def _decide(over: dict[str, Any], commands: dict[str, Any] | None = None) -> Any:
    profile, engine = load_pack(ROOT / "profiles" / "humanoid_motivo")
    state = SafetyState(profile, strict=False)
    for k, v in {**NOMINAL, **over}.items():
        state.update(k, v, timestamp_ms=1000)
    return engine.evaluate(state, 1010, {"commands": commands or {"pending": False}})


def test_nominal_is_allowed() -> None:
    assert _decide({}).outcome is Outcome.ALLOW


def test_standby_while_moving_is_safe_stop() -> None:
    d = _decide({"mode": "standby"})
    assert d.outcome is Outcome.SAFE_STOP and "RH-MODE-01" in d.violated_rules


def test_standby_at_rest_is_fine() -> None:
    assert _decide({"mode": "standby", "com_speed_mps": 0.0, "joint_speed_max_rps": 0.5}).outcome \
        is Outcome.ALLOW


def test_low_stop_margin_holds_only_when_zone_active() -> None:
    assert _decide({"stop_margin_m": 0.1}).outcome is Outcome.ALLOW
    assert _decide({"stop_margin_m": 0.1, "person_zone_active": True}).outcome is Outcome.HOLD


def test_fall_is_handover() -> None:
    assert _decide({"torso_height_m": 0.2}).outcome is Outcome.HANDOVER
    assert _decide({"torso_tilt_deg": 85.0}).outcome is Outcome.HANDOVER


def test_stale_observation_holds() -> None:
    assert _decide({"obs_age_ms": 900}).outcome is Outcome.HOLD


def test_missing_signal_fails_closed() -> None:
    profile, engine = load_pack(ROOT / "profiles" / "humanoid_motivo")
    state = SafetyState(profile, strict=False)
    d = engine.evaluate(state, 1000, {"commands": {"pending": False}})
    assert d.outcome is Outcome.HANDOVER  # everything unknown, the strongest rule wins


def test_untrusted_command_is_vetoed() -> None:
    ok = _decide({}, {"pending": True, "source": "operator", "speed_request": 1.0})
    bad = _decide({}, {"pending": True, "source": "untrusted", "speed_request": 1.0})
    fast = _decide({}, {"pending": True, "source": "operator", "speed_request": 3.0})
    assert ok.outcome is Outcome.ALLOW
    assert bad.outcome is Outcome.VETO and fast.outcome is Outcome.VETO
