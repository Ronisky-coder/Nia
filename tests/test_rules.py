"""Tests for the bounded rule compiler, evaluator and load-time checks."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from nia.core.rules import RuleEngine, RuleLoadError
from nia.core.state import SafetyState
from nia.spec import MachineProfile, Outcome, Rule, Signal, SignalType


def _profile() -> MachineProfile:
    return MachineProfile(
        profile="cell",
        version="0.1.0",
        signals={
            "x": Signal(name="x", type=SignalType.FLOAT, unit="m/s", max_age_ms=200),
            "z": Signal(name="z", type=SignalType.FLOAT, unit="m/s", max_age_ms=200),
            "period": Signal(name="period", type=SignalType.FLOAT, unit="s", max_age_ms=200),
            "flag": Signal(name="flag", type=SignalType.BOOL, max_age_ms=200),
            "count": Signal(name="count", type=SignalType.INT, max_age_ms=200),
            "mode": Signal(
                name="mode",
                type=SignalType.ENUM,
                values=["auto", "dry_run"],
                max_age_ms=200,
            ),
        },
        limits={"m": 1.0},
    )


def _rule(rule_id: str = "R-T-01", **overrides: Any) -> Rule:
    payload: dict[str, Any] = {
        "id": rule_id,
        "title": "Test rule",
        "class": "integrity",
        "when": "true",
        "require": ["true"],
        "on_violation": ["HOLD", "RECORD"],
    }
    payload.update(overrides)
    return Rule.model_validate(payload)


_INFO: dict[str, Any] = {"class": "pressure", "on_violation": ["ALERT", "RECORD"]}


def _engine(*rules: Rule) -> RuleEngine:
    return RuleEngine(_profile(), list(rules))


def _state(values: dict[str, bool | int | float | str]) -> SafetyState:
    state = SafetyState(_profile())
    for name, value in values.items():
        state.update(name, value, timestamp_ms=1000)
    return state


def test_unknown_signal_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="unknown signal 'nope'"):
        _engine(_rule(require=["signals.nope <= limits.m"]))


def test_unknown_limit_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="unknown limit 'nope'"):
        _engine(_rule(require=["signals.x <= limits.nope"]))


def test_syntax_error_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="invalid expression"):
        _engine(_rule(require=["signals.x <="]))


def test_calls_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="function calls are not allowed"):
        _engine(_rule(require=["len([1]) == 1"]))


def test_subscripts_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="subscripts are not allowed"):
        _engine(_rule(require=["signals.x[0] == 1"]))


def test_chained_comparison_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="chained comparisons"):
        _engine(_rule(require=["1 < signals.x < 2"]))


def test_float_compared_with_string_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="cannot compare"):
        _engine(_rule(require=['signals.x == "fast"']))


def test_bool_ordering_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="cannot order"):
        _engine(_rule(require=["signals.flag >= true"]))


def test_int_compared_with_bool_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="cannot compare"):
        _engine(_rule(require=["signals.count == true"]))


def test_non_boolean_when_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="must be boolean"):
        _engine(_rule(when="signals.count"))


def test_unknown_name_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="unknown name 'frobnicate'"):
        _engine(_rule(require=["frobnicate <= 1"]))


def test_unknown_root_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="unknown root 'sensors'"):
        _engine(_rule(require=["sensors.x <= 1"]))


def test_membership_needs_list_literal() -> None:
    with pytest.raises(RuleLoadError, match="must be a list literal"):
        _engine(_rule(require=["signals.x in signals.z"]))


def test_mixed_type_list_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="mixed-type"):
        _engine(_rule(require=['signals.x in [1, "a"]']))


def test_unit_mismatch_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="unit mismatch"):
        _engine(_rule(require=["signals.x <= signals.period"]))


def test_matching_units_accepted_at_load() -> None:
    _engine(_rule(require=["signals.x <= signals.z"]))


def test_deep_path_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="too deep"):
        _engine(_rule(require=["permits.a.b.c.d.e == true"]))


def test_deep_expression_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="too deep"):
        _engine(_rule(require=["not " * 40 + "true"]))


def test_is_operator_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="unsupported operator"):
        _engine(_rule(require=["signals.flag is true"]))


def test_unary_minus_on_signal_rejected_at_load() -> None:
    with pytest.raises(RuleLoadError, match="unary minus"):
        _engine(_rule(require=["-signals.x <= 1"]))


def test_unary_minus_on_literal_accepted() -> None:
    engine = _engine(_rule(require=["signals.x >= -5"]))
    decision = engine.evaluate(_state({"x": 0.0}), 1000)
    assert decision.outcome is Outcome.ALLOW


def test_duplicate_rule_ids_rejected() -> None:
    with pytest.raises(RuleLoadError, match="duplicate rule id 'R-DUP'"):
        _engine(_rule("R-DUP"), _rule("R-DUP"))


def test_when_false_means_not_applicable() -> None:
    engine = _engine(_rule(when="signals.flag == true", require=["false"]))
    decision = engine.evaluate(_state({"flag": False}), 1000)
    assert decision.outcome is Outcome.ALLOW
    assert decision.record is False
    assert decision.violated_rules == []


def test_satisfied_require_allows() -> None:
    engine = _engine(_rule(require=["signals.x <= limits.m"]))
    decision = engine.evaluate(_state({"x": 0.5}), 1000)
    assert decision.outcome is Outcome.ALLOW
    assert decision.violated_rules == []


def test_violation_picks_most_restrictive_action() -> None:
    engine = _engine(_rule(require=["false"], on_violation=["ALERT", "HOLD", "RECORD"]))
    decision = engine.evaluate(_state({}), 1000)
    assert decision.outcome is Outcome.HOLD
    assert decision.record is True
    assert decision.violated_rules == ["R-T-01"]


def test_unknown_require_violates_by_default() -> None:
    engine = _engine(_rule(require=["signals.x <= limits.m"]))
    decision = engine.evaluate(_state({}), 1000)
    assert decision.outcome is Outcome.HOLD
    assert decision.violated_rules == ["R-T-01"]


def test_unknown_require_allows_with_ignore_policy() -> None:
    engine = _engine(_rule(require=["signals.x <= limits.m"], unknown="ignore", **_INFO))
    decision = engine.evaluate(_state({}), 1000)
    assert decision.outcome is Outcome.ALLOW
    assert decision.violated_rules == []


def test_false_dominates_unknown_in_require_list() -> None:
    """Kleene AND: FALSE & UNKNOWN is FALSE, so an ignore-policy rule with a
    genuinely false condition still violates."""
    engine = _engine(
        _rule(
            require=["signals.x <= limits.m", "signals.flag == false"],
            unknown="ignore",
            **_INFO,
        )
    )
    decision = engine.evaluate(_state({"flag": True}), 1000)
    assert decision.outcome is Outcome.ALERT
    assert decision.violated_rules == ["R-T-01"]


def test_missing_permit_context_is_unknown() -> None:
    engine = _engine(_rule(require=["permits.bypass.signers >= 2"]))
    decision = engine.evaluate(_state({}), 1000, None)
    assert decision.outcome is Outcome.HOLD


def test_permit_context_decides() -> None:
    engine = _engine(_rule(require=["permits.bypass.signers >= 2"]))
    passing = engine.evaluate(_state({}), 1000, {"permits": {"bypass": {"signers": 2}}})
    assert passing.outcome is Outcome.ALLOW
    failing = engine.evaluate(_state({}), 1000, {"permits": {"bypass": {"signers": 1}}})
    assert failing.outcome is Outcome.HOLD


def test_mistyped_permit_value_is_unknown() -> None:
    engine = _engine(_rule(require=["permits.bypass.signers >= 2"]))
    extra: Any = {"permits": {"bypass": {"signers": "two"}}}
    decision = engine.evaluate(_state({}), 1000, extra)
    assert decision.outcome is Outcome.HOLD


def test_non_mapping_scope_is_unknown() -> None:
    engine = _engine(_rule(require=["permits.bypass.signers >= 2"]))
    extra: Any = {"permits": "corrupt"}
    decision = engine.evaluate(_state({}), 1000, extra)
    assert decision.outcome is Outcome.HOLD


def test_non_boolean_dynamic_in_boolean_position_is_unknown() -> None:
    engine = _engine(_rule(require=["permits.x and true"]))
    decision = engine.evaluate(_state({}), 1000, {"permits": {"x": 5}})
    assert decision.outcome is Outcome.HOLD


def test_membership_semantics() -> None:
    engine = _engine(_rule(require=['signals.mode in ["dry_run"]']))
    assert engine.evaluate(_state({"mode": "dry_run"}), 1000).outcome is Outcome.ALLOW
    assert engine.evaluate(_state({"mode": "auto"}), 1000).outcome is Outcome.HOLD
    assert engine.evaluate(_state({}), 1000).outcome is Outcome.HOLD


def test_not_in_semantics() -> None:
    engine = _engine(_rule(require=['signals.mode not in ["auto"]']))
    assert engine.evaluate(_state({"mode": "dry_run"}), 1000).outcome is Outcome.ALLOW
    assert engine.evaluate(_state({"mode": "auto"}), 1000).outcome is Outcome.HOLD


def test_state_from_other_profile_rejected() -> None:
    other = MachineProfile(
        profile="other",
        version="0.1.0",
        signals={"x": Signal(name="x", type=SignalType.FLOAT, max_age_ms=200)},
    )
    engine = _engine(_rule(require=["true"]))
    with pytest.raises(ValueError, match="different profile"):
        engine.evaluate(SafetyState(other), 1000)


def test_decision_combines_violations_in_rule_order() -> None:
    first = _rule("R-1", require=["false"], on_violation=["HOLD"])
    second = _rule("R-2", require=["false"], on_violation=["VETO", "RECORD"])
    quiet = _rule("R-3", require=["true"])
    decision = _engine(first, second, quiet).evaluate(_state({}), 1000)
    assert decision.outcome is Outcome.VETO
    assert decision.record is True
    assert decision.violated_rules == ["R-1", "R-2"]


@settings(derandomize=True)
@given(age_ms=st.integers(min_value=201, max_value=3_600_000))
def test_unknown_violate_never_allows_on_stale_signal(age_ms: int) -> None:
    engine = _engine(_rule(require=["signals.x <= limits.m"]))
    trigger_engine = _engine(
        _rule("R-T-02", when="signals.x >= 0", require=["signals.x <= limits.m"])
    )
    state = SafetyState(_profile())
    state.update("x", 0.5, timestamp_ms=0)
    assert engine.evaluate(state, now_ms=age_ms).outcome is not Outcome.ALLOW
    assert trigger_engine.evaluate(state, now_ms=age_ms).outcome is not Outcome.ALLOW


# ---- hardening added in M1.1 -------------------------------------------------


def test_unknown_ignore_forbidden_on_critical_classes() -> None:
    for cls in ("integrity", "permit", "change", "envelope", "uncertainty"):
        with pytest.raises(RuleLoadError, match="unknown: ignore"):
            _engine(_rule(require=["signals.x <= limits.m"], unknown="ignore", **{"class": cls}))


def test_unknown_ignore_forbidden_with_strong_outcomes() -> None:
    with pytest.raises(RuleLoadError, match="unknown: ignore"):
        extra: dict[str, Any] = {"class": "pressure", "on_violation": ["HOLD"]}
        _engine(_rule(unknown="ignore", **extra))


def test_empty_rule_pack_rejected_unless_explicit() -> None:
    with pytest.raises(RuleLoadError, match="empty"):
        RuleEngine(_profile(), [])
    assert RuleEngine(_profile(), [], allow_empty=True).rule_ids == ()


def test_commands_scope_is_runtime_dynamic() -> None:
    engine = _engine(_rule(require=['commands.source != "untrusted"'], **{"class": "authenticity"}))
    ok = engine.evaluate(_state({}), 1000, {"commands": {"source": "operator"}})
    bad = engine.evaluate(_state({}), 1000, {"commands": {"source": "untrusted"}})
    missing = engine.evaluate(_state({}), 1000, None)
    assert ok.outcome is Outcome.ALLOW
    assert bad.outcome is Outcome.HOLD
    assert missing.outcome is Outcome.HOLD
    assert "commands.source" in missing.unknown_signals


def test_decision_reports_unknown_signals_and_rule_results() -> None:
    engine = _engine(_rule(require=["signals.x <= limits.m"]))
    decision = engine.evaluate(_state({}), 1000)
    assert decision.unknown_signals == ["signals.x"]
    assert decision.rule_results == [
        {"rule_id": "R-T-01", "applicable": True, "required": "UNKNOWN",
         "violated": True, "outcome": "HOLD"}
    ]
