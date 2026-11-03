"""YAML loading: safe, duplicate-key-rejecting, file-naming errors, real robot_cell pack."""

from __future__ import annotations

from pathlib import Path

import pytest

from nia.core.pack import load_pack
from nia.core.state import SafetyState
from nia.spec import Outcome
from nia.spec.loader import LoadError, load_profile, load_rules

ROOT = Path(__file__).resolve().parents[1]


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_duplicate_key_rejected_with_file_name(tmp_path: Path) -> None:
    path = _write(tmp_path, "profile.yaml", "profile: a\nversion: '1'\nprofile: b\n")
    with pytest.raises(LoadError, match=r"profile\.yaml.*duplicate key 'profile'"):
        load_profile(path)


def test_duplicate_limit_key_rejected(tmp_path: Path) -> None:
    text = (
        "profile: p\nversion: '1'\nsignals: {}\n"
        "limits:\n  speed: 1.0\n  speed: 2.0\n"
    )
    with pytest.raises(LoadError, match="duplicate key 'speed'"):
        load_profile(_write(tmp_path, "profile.yaml", text))


def test_bad_profile_error_names_file(tmp_path: Path) -> None:
    path = _write(tmp_path, "profile.yaml", "profile: ''\nversion: '1'\n")
    with pytest.raises(LoadError, match=r"profile\.yaml"):
        load_profile(path)


def test_rules_must_be_a_list(tmp_path: Path) -> None:
    with pytest.raises(LoadError, match="YAML list"):
        load_rules(_write(tmp_path, "rules.yaml", "id: x\n"))


def test_unknown_signal_in_rules_names_file(tmp_path: Path) -> None:
    pdir = tmp_path / "p"
    pdir.mkdir()
    _write(pdir, "profile.yaml", "profile: p\nversion: '1'\nsignals: {}\nlimits: {}\n")
    _write(
        pdir, "rules.yaml",
        "- id: R1\n  title: t\n  class: integrity\n  when: 'true'\n"
        "  require: signals.nope <= 1.0\n  on_violation: [HOLD]\n",
    )
    with pytest.raises(LoadError, match=r"rules\.yaml.*unknown signal 'nope'"):
        load_pack(pdir)


def test_robot_cell_pack_loads_and_decides() -> None:
    profile, engine = load_pack(ROOT / "profiles" / "robot_cell")
    state = SafetyState(profile)
    values: dict[str, bool | int | float | str] = {
        "mode": "dry_run", "axis_speed_max": 0.4, "interlock_bypass": False,
        "persons_in_zone": 1, "config_hash": "abc",
    }
    for name, value in values.items():
        state.update(name, value, timestamp_ms=1000)
    decision = engine.evaluate(state, 1050, {"permits": {}, "changes": {}, "baseline": {}})
    assert decision.outcome is Outcome.SAFE_STOP
    assert "R-MODE-01" in decision.violated_rules


def test_unquoted_yaml_booleans_become_condition_strings(tmp_path: Path) -> None:
    path = _write(
        tmp_path, "rules.yaml",
        "- id: R1\n  title: t\n  class: integrity\n  when: true\n  require: [true]\n"
        "  on_violation: [HOLD]\n",
    )
    rules = load_rules(path)
    assert rules[0].when == "true" and rules[0].require == ["true"]
