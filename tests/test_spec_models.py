"""Tests for nia.spec models and JSON Schema export."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from nia.spec import (
    SCHEMAS,
    Decision,
    MachineProfile,
    Outcome,
    Rule,
    export_schemas,
)


def _rule_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": "R-TEST-01",
        "title": "Test rule",
        "class": "integrity",
        "when": "true",
        "require": ["true"],
        "on_violation": ["HOLD", "RECORD"],
    }
    payload.update(overrides)
    return payload


def test_signal_enum_requires_values() -> None:
    from nia.spec import Signal

    with pytest.raises(ValidationError, match="non-empty 'values' list"):
        Signal.model_validate({"name": "mode", "type": "enum", "max_age_ms": 200})


def test_signal_values_forbidden_for_non_enum() -> None:
    from nia.spec import Signal

    with pytest.raises(ValidationError, match="only allowed for enum"):
        Signal.model_validate(
            {"name": "x", "type": "float", "values": ["a"], "max_age_ms": 100}
        )


def test_signal_max_age_must_be_positive() -> None:
    from nia.spec import Signal

    with pytest.raises(ValidationError):
        Signal.model_validate({"name": "x", "type": "float", "max_age_ms": 0})


def test_profile_accepts_mapping_form_signals() -> None:
    profile = MachineProfile.model_validate(
        {
            "profile": "cell",
            "version": "0.1.0",
            "signals": {"x": {"type": "float", "max_age_ms": 100}},
            "limits": {"m": 1.0},
        }
    )
    assert profile.signals["x"].name == "x"
    assert profile.signals["x"].max_age_ms == 100


def test_profile_accepts_list_form_signals() -> None:
    profile = MachineProfile.model_validate(
        {
            "profile": "cell",
            "version": "0.1.0",
            "signals": [{"name": "x", "type": "float", "max_age_ms": 100}],
        }
    )
    assert profile.signals["x"].name == "x"


def test_profile_rejects_duplicate_signal_names() -> None:
    with pytest.raises(ValidationError, match="duplicate signal"):
        MachineProfile.model_validate(
            {
                "profile": "cell",
                "version": "0.1.0",
                "signals": [
                    {"name": "x", "type": "float", "max_age_ms": 100},
                    {"name": "x", "type": "int", "max_age_ms": 100},
                ],
            }
        )


def test_rule_single_require_string_becomes_list() -> None:
    rule = Rule.model_validate(_rule_payload(require="signals.x <= limits.m"))
    assert rule.require == ["signals.x <= limits.m"]
    assert rule.rule_class.value == "integrity"
    assert rule.unknown.value == "violate"


def test_rule_rejects_unknown_on_violation_action() -> None:
    with pytest.raises(ValidationError, match="unknown on_violation action 'EXPLODE'"):
        Rule.model_validate(_rule_payload(on_violation=["EXPLODE"]))


def test_rule_rejects_record_only_on_violation() -> None:
    with pytest.raises(ValidationError, match="must name at least one outcome"):
        Rule.model_validate(_rule_payload(on_violation=["RECORD"]))


def test_rule_rejects_empty_conditions() -> None:
    with pytest.raises(ValidationError, match="empty require condition"):
        Rule.model_validate(_rule_payload(require=["   "]))
    with pytest.raises(ValidationError, match="empty when condition"):
        Rule.model_validate(_rule_payload(when="   "))


def test_rule_rejects_empty_require_list() -> None:
    with pytest.raises(ValidationError):
        Rule.model_validate(_rule_payload(require=[]))


def test_decision_defaults() -> None:
    decision = Decision()
    assert decision.outcome is Outcome.ALLOW
    assert decision.record is False
    assert decision.violated_rules == []


def test_schemas_export_to_json(tmp_path: Path) -> None:
    written = export_schemas(tmp_path)
    assert [path.name for path in written] == [
        "Decision.schema.json",
        "MachineProfile.schema.json",
        "Rule.schema.json",
        "Signal.schema.json",
    ]
    for path in written:
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert schema["title"] == path.stem.replace(".schema", "")
    rule_schema = json.loads((tmp_path / "Rule.schema.json").read_text(encoding="utf-8"))
    assert "class" in rule_schema["properties"]
    assert set(SCHEMAS) == {"MachineProfile", "Signal", "Rule", "Decision"}
