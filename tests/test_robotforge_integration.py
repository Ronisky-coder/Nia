"""Spec-to-profile conversion: derived numbers, honesty about gaps, generated packs that really load."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from nia.core.pack import load_pack
from nia.core.state import SafetyState
from nia.integrations.robotforge import (
    Assumptions,
    SpecError,
    StopCalculator,
    derive,
    stop_distance_m,
    write_pack,
)
from nia.runtime.cli import app
from nia.spec import Outcome

SPEC: dict[str, Any] = {
    "name": "Test Rover", "drivetrain": "differential", "length_m": 0.4, "width_m": 0.3, "height_m": 0.25,
    "mass_kg": 6.0, "ground_clearance_m": 0.03,
    "wheel": {"diameter_m": 0.1, "width_m": 0.03, "count": 4, "driven": True},
    "motor": {"kind": "dc_gearmotor", "voltage_v": 12, "count": 2, "stall_torque_nm": 1.5},
    "sensors": [{"kind": "lidar_2d", "range_m": 12.0}, {"kind": "imu"}],
}


def _pack(tmp_path: Path, spec: dict[str, Any] | None = None, **kw: Any) -> Path:
    out = tmp_path / "pack"
    write_pack(spec or SPEC, out, **kw)
    return out


def _decide(pack: Path, signals: dict[str, Any], commands: dict[str, Any] | None = None) -> Any:
    profile, engine = load_pack(pack)
    state = SafetyState(profile, strict=False)
    base = {"mode": "active", "speed_mps": 0.5, "cmd_speed_mps": 0.5, "tilt_deg": 2.0,
            "person_zone_active": False, "stop_distance_m": 0.3, "stop_margin_m": 5.0, "obs_age_ms": 0}
    for k, v in {**base, **signals}.items():
        state.update(k, v, timestamp_ms=1000)
    return engine.evaluate(state, 1010, {"commands": commands or {"pending": False}})


def test_derived_numbers_match_hand_calculation() -> None:
    d = derive(SPEC, max_speed_mps=1.0)
    a_motor = 0.4 * 1.5 * 2 / 0.05 / 6.0           # 4.0 m/s^2
    assert d.value("decel_mps2") == pytest.approx(0.7 * min(a_motor, 0.4 * 9.81))
    tip = math.degrees(math.atan(0.15 / 0.125))
    assert d.value("tip_angle_deg") == pytest.approx(tip) and d.value("max_tilt_deg") == pytest.approx(tip / 2)
    assert d.value("zone_margin_m") == pytest.approx(0.7)
    assert d.value("sensing_budget_m") == pytest.approx(6.0)
    decel = d.value("decel_mps2")
    assert decel is not None
    at = decel * 0.2
    assert d.value("max_speed_perception_mps") == pytest.approx(-at + math.sqrt(at * at + 2 * decel * 6.0))
    assert d.items["decel_mps2"].kind == "derived" and d.items["max_speed_mps"].kind == "input"
    assert d.items["mu"].kind == "assumed"


def test_stop_distance_and_calculator(tmp_path: Path) -> None:
    pack = _pack(tmp_path)
    calc = StopCalculator.from_provenance(pack / "provenance.json")
    assert calc.distance(1.0) == pytest.approx(stop_distance_m(1.0, calc.decel_mps2, 0.2))
    assert calc.distance(0.0) == 0.0 and calc.margin(2.0, 1.0) == pytest.approx(2.0 - calc.distance(1.0))
    assert calc.distance(2.0) > calc.distance(1.0)


def test_generated_pack_loads_and_nominal_is_allowed(tmp_path: Path) -> None:
    pack = _pack(tmp_path, max_speed_mps=1.0)
    assert _decide(pack, {}).outcome is Outcome.ALLOW


def test_generated_rules_decide_as_intended(tmp_path: Path) -> None:
    pack = _pack(tmp_path, max_speed_mps=1.0)
    assert _decide(pack, {"mode": "standby", "speed_mps": 0.4}).outcome is Outcome.SAFE_STOP
    assert _decide(pack, {"tilt_deg": 30.0}).outcome is Outcome.SAFE_STOP      # above max_tilt (25 deg)
    assert _decide(pack, {"tilt_deg": 55.0}).outcome is Outcome.HANDOVER       # above the tip angle
    assert _decide(pack, {"person_zone_active": True, "stop_margin_m": 0.2}).outcome is Outcome.HOLD
    assert _decide(pack, {"person_zone_active": False, "stop_margin_m": 0.2}).outcome is Outcome.ALLOW
    assert _decide(pack, {"obs_age_ms": 900}).outcome is Outcome.HOLD
    assert _decide(pack, {"stop_distance_m": 9.0}).outcome is Outcome.HOLD     # cannot stop within the budget
    assert _decide(pack, {"cmd_speed_mps": 1.5}).outcome is Outcome.HOLD
    assert _decide(pack, {}, {"pending": True, "source": "untrusted", "speed_request": 0.5}).outcome \
        is Outcome.VETO
    assert _decide(pack, {}, {"pending": True, "source": "operator", "speed_request": 2.0}).outcome \
        is Outcome.VETO
    assert _decide(pack, {}, {"pending": True, "source": "operator", "speed_request": 0.8}).outcome \
        is Outcome.ALLOW


def test_without_max_speed_the_speed_rules_are_left_out_and_reported(tmp_path: Path) -> None:
    pack = _pack(tmp_path)
    rules = (pack / "rules.yaml").read_text()
    assert "RR-SPD-01" not in rules and "speed_request" not in rules
    prov = json.loads((pack / "provenance.json").read_text())
    assert "max_speed_mps" in [n["name"] for n in prov["not_derived"]]
    assert _decide(pack, {}, {"pending": True, "source": "operator"}).outcome is Outcome.ALLOW


def test_missing_motor_omits_stop_rules_but_still_loads(tmp_path: Path) -> None:
    spec = copy.deepcopy(SPEC)
    del spec["motor"]
    d = derive(spec)
    assert d.value("decel_mps2") is None
    reasons = {n["name"]: n["reason"] for n in d.not_derived}
    assert "decel_mps2" in reasons and "sensing_budget_m" in reasons
    pack = _pack(tmp_path, spec)
    rules = (pack / "rules.yaml").read_text()
    assert "RR-ZONE-01" not in rules and "RR-PERC-01" not in rules and "RR-TILT-01" in rules
    assert _decide(pack, {}).outcome is Outcome.ALLOW


def test_undriven_wheels_mean_no_braking_estimate() -> None:
    spec = copy.deepcopy(SPEC)
    spec["wheel"]["driven"] = False
    assert "not marked driven" in {n["name"]: n["reason"] for n in derive(spec).not_derived}["decel_mps2"]


def test_no_range_sensor_means_no_perception_rule() -> None:
    spec = copy.deepcopy(SPEC)
    spec["sensors"] = [{"kind": "imu"}]
    names = [n["name"] for n in derive(spec).not_derived]
    assert "sensing_budget_m" in names and derive(spec).value("decel_mps2") is not None


def test_unsupported_and_invalid_specs_are_rejected_clearly() -> None:
    with pytest.raises(SpecError, match="not supported yet"):
        derive({**SPEC, "drivetrain": "humanoid"})
    with pytest.raises(SpecError, match="unknown drivetrain"):
        derive({**SPEC, "drivetrain": "teleporter"})
    with pytest.raises(SpecError, match="does not look like a RobotForge robot spec"):
        derive({"title": "a report", "checks": []})
    with pytest.raises(SpecError, match="mass_kg"):
        derive({**SPEC, "mass_kg": -1})
    bad = copy.deepcopy(SPEC)
    del bad["width_m"]
    with pytest.raises(SpecError, match="width_m"):
        derive(bad)


def test_conservative_direction_of_assumptions() -> None:
    base = derive(SPEC).value("decel_mps2")
    low_friction = derive(SPEC, assumptions=Assumptions(mu=0.2)).value("decel_mps2")
    assert base is not None and low_friction is not None and low_friction < base
    heavy = derive({**SPEC, "mass_kg": 30.0}).value("decel_mps2")
    assert heavy is not None and heavy <= base


def test_provenance_labels_fingerprint_and_determinism(tmp_path: Path) -> None:
    a = _pack(tmp_path / "a", max_speed_mps=1.0)
    b = _pack(tmp_path / "b", max_speed_mps=1.0)
    for name in ("profile.yaml", "rules.yaml", "provenance.json"):
        assert (a / name).read_text() == (b / name).read_text()
    prov = json.loads((a / "provenance.json").read_text())
    assert len(prov["spec_sha256"]) == 64 and prov["spec_sha256"] in (a / "profile.yaml").read_text()
    assert {i["kind"] for i in prov["items"]} <= {"derived", "assumed", "input"}
    assert all(i["basis"] for i in prov["items"]) and "Not a safety validation" in prov["caveat"]
    changed = derive({**SPEC, "mass_kg": 7.0})
    assert changed.spec_sha256 != prov["spec_sha256"]


def test_refuses_to_overwrite_without_force(tmp_path: Path) -> None:
    out = tmp_path / "pack"
    write_pack(SPEC, out)
    with pytest.raises(SpecError, match="--force"):
        write_pack(SPEC, out)
    write_pack(SPEC, out, force=True)


def test_cli_from_spec_end_to_end(tmp_path: Path) -> None:
    spec_file = tmp_path / "rover.json"
    spec_file.write_text(json.dumps(SPEC))
    out = tmp_path / "out"
    r = CliRunner().invoke(app, ["profile", "from-spec", str(spec_file), "--out", str(out), "--max-speed", "1.0"])
    assert r.exit_code == 0, r.stdout
    assert (out / "profile.yaml").exists() and "  not derived:" not in r.stdout
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"mode": "standby", "speed_mps": 0.4, "cmd_speed_mps": 0.4, "tilt_deg": 1.0,
                                 "person_zone_active": False, "stop_distance_m": 0.2, "stop_margin_m": 3.0,
                                 "obs_age_ms": 0}))
    d = CliRunner().invoke(app, ["decide", "--profile", str(out), "--state", str(state), "--now-ms", "1000"])
    assert d.exit_code == 0 and json.loads(d.stdout)["outcome"] == "SAFE_STOP"
    again = CliRunner().invoke(app, ["profile", "from-spec", str(spec_file), "--out", str(out)])
    assert again.exit_code == 2 and "--force" in (again.stdout + again.stderr)
    r2 = CliRunner().invoke(app, ["profile", "from-spec", str(spec_file), "--out", str(tmp_path / "o2")])
    assert r2.exit_code == 0 and "not derived: max_speed_mps" in r2.stdout


def test_cli_rejects_unsupported_spec(tmp_path: Path) -> None:
    spec_file = tmp_path / "h.json"
    spec_file.write_text(json.dumps({**SPEC, "drivetrain": "humanoid"}))
    r = CliRunner().invoke(app, ["profile", "from-spec", str(spec_file), "--out", str(tmp_path / "x")])
    assert r.exit_code == 2 and "not supported yet" in (r.stdout + r.stderr)
