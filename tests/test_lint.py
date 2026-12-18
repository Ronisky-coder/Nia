"""nia lint: static checks on profile packs, reported all at once with stable codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from nia.lint import lint_pack, sort_findings
from nia.runtime.cli import app

ROOT = Path(__file__).resolve().parents[1]

PROFILE = """profile: t
version: "1"
signals:
  speed_mps: {type: float, unit: m/s, max_age_ms: 200}
  mode: {type: enum, values: [active, standby], max_age_ms: 200}
limits:
  max_speed: 1.0
  rest_speed: 0.05
"""
RULES = """- id: R-SPD
  title: speed
  class: envelope
  when: "true"
  require: signals.speed_mps <= limits.max_speed
  unknown: violate
  on_violation: [HOLD, RECORD]
- id: R-MODE
  title: standby
  class: integrity
  when: signals.mode == "standby"
  require: signals.speed_mps <= limits.rest_speed
  unknown: violate
  on_violation: [SAFE_STOP, RECORD]
"""


def pack(tmp: Path, profile: str = PROFILE, rules: str = RULES, derived: str | None = None) -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "profile.yaml").write_text(profile)
    (tmp / "rules.yaml").write_text(rules)
    if derived is not None:
        (tmp / "derived.yaml").write_text(derived)
    return tmp


def codes(path: Path) -> list[str]:
    return [f.code for f in lint_pack(path)]


def test_shipped_packs_have_no_errors() -> None:
    for name in ("toy", "robot_cell", "humanoid_motivo", "robot_arm"):
        bad = [f for f in lint_pack(ROOT / "profiles" / name) if f.level == "ERROR"]
        assert bad == [], f"{name}: {bad}"


def test_arm_template_warns_that_every_tier_is_disabled() -> None:
    found = [f for f in lint_pack(ROOT / "profiles" / "robot_arm") if f.code == "W102"]
    assert len(found) == 10 and all("affects: RA-" in f.message for f in found)


def test_clean_pack_has_no_errors_or_warnings(tmp_path: Path) -> None:
    findings = lint_pack(pack(tmp_path))
    assert [f for f in findings if f.level != "INFO"] == []


def test_all_problems_are_reported_in_one_pass(tmp_path: Path) -> None:
    rules = RULES.replace("signals.speed_mps <= limits.max_speed", "signals.nope <= limits.missing")
    found = lint_pack(pack(tmp_path, rules=rules))
    messages = [f.message for f in found if f.code == "E101"]
    assert "unknown signal 'nope'" in messages and "unknown limit 'missing'" in messages


def test_rule_compile_errors_are_named(tmp_path: Path) -> None:
    rules = RULES.replace("unknown: violate\n  on_violation: [SAFE_STOP, RECORD]",
                          "unknown: ignore\n  on_violation: [SAFE_STOP, RECORD]")
    found = [f for f in lint_pack(pack(tmp_path, rules=rules)) if f.code == "E102"]
    assert found and "unknown: ignore" in found[0].message and "R-MODE" in found[0].where


def test_load_failures_stop_early_with_a_clear_code(tmp_path: Path) -> None:
    assert codes(pack(tmp_path / "a", profile="profile: a\nversion: '1'\nprofile: b\n")) == ["L001"]
    assert codes(pack(tmp_path / "b", rules="id: x\n")) == ["L002"]
    assert "L003" in codes(pack(tmp_path / "c", rules="[]\n"))
    assert codes(tmp_path / "missing") == ["L001"]


def test_rules_that_can_never_apply_or_fire(tmp_path: Path) -> None:
    rules = RULES.replace('when: "true"', 'when: "false"') + """- id: R-NEVER
  title: never
  class: envelope
  when: "true"
  require: "true"
  unknown: violate
  on_violation: [ALERT, RECORD]
"""
    found = codes(pack(tmp_path, rules=rules))
    assert "W201" in found and "W202" in found


def test_identical_conditions_are_flagged_by_outcome(tmp_path: Path) -> None:
    same = RULES + RULES.split("- id: R-MODE")[0].replace("R-SPD", "R-SPD2")
    assert "I201" in codes(pack(tmp_path / "a", rules=same))
    differing = same.replace("R-SPD2\n  title: speed\n  class: envelope\n  when: \"true\"\n  require: "
                             "signals.speed_mps <= limits.max_speed\n  unknown: violate\n  on_violation: [HOLD, RECORD]",
                             "R-SPD2\n  title: speed\n  class: envelope\n  when: \"true\"\n  require: "
                             "signals.speed_mps <= limits.max_speed\n  unknown: violate\n  on_violation: [SAFE_STOP, RECORD]")
    assert "W203" in codes(pack(tmp_path / "b", rules=differing))


def test_unused_signals_and_limits(tmp_path: Path) -> None:
    profile = PROFILE.replace("limits:", "  extra: {type: float, max_age_ms: 200}\nlimits:") + "  spare: 3.0\n"
    found = {f.code: f.message for f in lint_pack(pack(tmp_path, profile=profile))}
    assert "extra" in found["W101"] and "spare" in found["I101"]


def test_disabled_placeholder_names_the_affected_rules(tmp_path: Path) -> None:
    profile = PROFILE.replace("max_speed: 1.0", "max_speed: 1000000.0")
    found = [f for f in lint_pack(pack(tmp_path, profile=profile)) if f.code == "W102"]
    assert len(found) == 1 and "R-SPD" in found[0].message


def test_typical_envelope_must_sit_inside_the_hard_limit(tmp_path: Path) -> None:
    profile = PROFILE + "  typical_x: 5.0\n  hard_x: 2.0\n"
    found = [f for f in lint_pack(pack(tmp_path, profile=profile)) if f.code == "E201"]
    assert len(found) == 1 and "typical_x" in found[0].message
    assert "E201" not in codes(pack(tmp_path / "ok", profile=PROFILE + "  typical_x: 1.0\n  hard_x: 2.0\n"))


def test_dictionary_unit_and_name_notes(tmp_path: Path) -> None:
    profile = PROFILE.replace("speed_mps: {type: float, unit: m/s", "ee_speed_mps: {type: float, unit: km/h")
    rules = RULES.replace("speed_mps", "ee_speed_mps")
    found = codes(pack(tmp_path, profile=profile, rules=rules))
    assert "W103" in found and "I103" not in found                   # ee_speed_mps and mode are in the dictionary
    assert "I103" in codes(pack(tmp_path / "custom"))                  # speed_mps is a custom name
    big = PROFILE.replace("max_age_ms: 200}\n  mode", "max_age_ms: 60000}\n  mode")
    assert "I102" in codes(pack(tmp_path / "b", profile=big))


def test_derived_file_checks(tmp_path: Path) -> None:
    good = "derived:\n  speed_mps_x2:\n    expr: 'rate(speed_mps) * 2'\n"
    found = lint_pack(pack(tmp_path / "a", derived=good))
    assert [f.code for f in found if f.level != "INFO"] == ["W301"]      # defined but not declared in the profile
    assert "E302" in codes(pack(tmp_path / "b", derived="derived:\n  bad:\n    expr: 'open(x)'\n"))
    assert "E301" in codes(pack(tmp_path / "c", derived="derived:\n  bad: {unit: m}\n"))
    chained = "derived:\n  a:\n    expr: 'abs(speed_mps)'\n  b:\n    expr: 'rate(a)'\n"
    assert "E302" not in codes(pack(tmp_path / "d", derived=chained))   # later formulas may use earlier ones
    backwards = "derived:\n  b:\n    expr: 'rate(a)'\n  a:\n    expr: 'abs(speed_mps)'\n"
    assert "E303" in codes(pack(tmp_path / "e", derived=backwards))     # ...but not the other way round


def test_findings_are_sorted_errors_first(tmp_path: Path) -> None:
    rules = RULES.replace("limits.max_speed", "limits.missing")
    levels = [f.level for f in sort_findings(lint_pack(pack(tmp_path, profile=PROFILE + "  spare: 1.0\n", rules=rules)))]
    assert levels == sorted(levels, key=["ERROR", "WARNING", "INFO"].index)


def test_cli_exit_codes_json_and_strict(tmp_path: Path) -> None:
    clean = pack(tmp_path / "clean")
    r = CliRunner().invoke(app, ["lint", str(clean)])
    assert r.exit_code == 0 and "0 errors, 0 warnings" in r.stdout
    bad = pack(tmp_path / "bad", rules=RULES.replace("limits.max_speed", "limits.missing"))
    r = CliRunner().invoke(app, ["lint", str(bad)])
    assert r.exit_code == 1 and "ERROR   E101" in r.stdout
    warn_only = pack(tmp_path / "warn", profile=PROFILE.replace("max_speed: 1.0", "max_speed: 1000000.0"))
    assert CliRunner().invoke(app, ["lint", str(warn_only)]).exit_code == 0
    assert CliRunner().invoke(app, ["lint", str(warn_only), "--strict"]).exit_code == 1
    j = CliRunner().invoke(app, ["lint", str(bad), "--json"])
    data = json.loads(j.stdout)
    assert data and {"level", "code", "message", "where"} <= set(data[0])
    assert CliRunner().invoke(app, ["lint", str(tmp_path / "nowhere")]).exit_code == 1


@pytest.mark.parametrize("name", ["toy", "robot_cell", "humanoid_motivo"])
def test_cli_passes_the_shipped_packs(name: str) -> None:
    assert CliRunner().invoke(app, ["lint", str(ROOT / "profiles" / name), "--strict"] if name == "toy" else
                              ["lint", str(ROOT / "profiles" / name)]).exit_code == 0
