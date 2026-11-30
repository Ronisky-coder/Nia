"""End-to-end M1 scenarios for the robot_cell profile and its four rules.

The profile and rules below mirror profiles/robot_cell/profile.yaml and
rules.yaml exactly (there is no YAML loader in M1: PyYAML is not a
dependency yet, so the YAML files are data only and these models are the
executable copy). Rule strings are copied verbatim to prove the section 6.2
format compiles and runs.
"""

from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from nia.core.rules import RuleEngine
from nia.core.state import SafetyState
from nia.spec import Action, Decision, MachineProfile, Outcome, Rule, Signal, SignalType

_MAPPING = "Openwist Constitution (verify article); applicable standard clause to be verified"


def _profile() -> MachineProfile:
    return MachineProfile(
        profile="robot_cell",
        version="0.1.0",
        signals={
            "mode": Signal(
                name="mode",
                type=SignalType.ENUM,
                values=["auto", "manual", "dry_run", "maintenance_locked"],
                max_age_ms=200,
            ),
            "axis_speed_max": Signal(
                name="axis_speed_max",
                type=SignalType.FLOAT,
                unit="m/s",
                max_age_ms=100,
            ),
            "interlock_bypass": Signal(
                name="interlock_bypass", type=SignalType.BOOL, max_age_ms=200
            ),
            "persons_in_zone": Signal(
                name="persons_in_zone",
                type=SignalType.INT,
                source="certified_presence",
                max_age_ms=150,
            ),
            "config_hash": Signal(
                name="config_hash", type=SignalType.STRING, max_age_ms=5000
            ),
        },
        limits={"rest_speed_eps": 0.01},
        actions={"safe_stop": Action(type="request", target="safety_layer.protective_stop")},
    )


def _rules() -> list[Rule]:
    return [
        Rule.model_validate(
            {
                "id": "R-MODE-01",
                "title": "Non-motion modes must not move",
                "class": "integrity",
                "when": 'signals.mode in ["dry_run", "maintenance_locked"]',
                "require": "signals.axis_speed_max <= limits.rest_speed_eps",
                "unknown": "violate",
                "on_violation": ["SAFE_STOP", "ALERT", "RECORD"],
                "mapping": _MAPPING,
            }
        ),
        Rule.model_validate(
            {
                "id": "R-BYP-01",
                "title": "Interlock bypass needs dual authorisation, "
                "expiry and no person in reach",
                "class": "permit",
                "when": "signals.interlock_bypass == true",
                "require": [
                    "permits.bypass.signers >= 2",
                    "permits.bypass.age_s <= 900",
                    "signals.persons_in_zone == 0",
                ],
                "unknown": "violate",
                "on_violation": ["HOLD", "ALERT", "RECORD"],
                "mapping": _MAPPING,
            }
        ),
        Rule.model_validate(
            {
                "id": "R-LONE-01",
                "title": "No lone worker in a hazard zone during maintenance",
                "class": "permit",
                "when": 'signals.mode == "maintenance_locked" and signals.persons_in_zone >= 1',
                "require": "signals.persons_in_zone >= 2 or permits.isolation.verified == true",
                "unknown": "violate",
                "on_violation": ["HOLD", "ALERT", "RECORD"],
                "mapping": _MAPPING,
            }
        ),
        Rule.model_validate(
            {
                "id": "R-CHG-01",
                "title": "Changes need a signed record and a passing regression run",
                "class": "change",
                "when": "signals.config_hash != baseline.config_hash",
                "require": ["changes.record.signed == true", "changes.regression.passed == true"],
                "unknown": "violate",
                "on_violation": ["VETO", "ALERT", "RECORD"],
                "mapping": _MAPPING,
            }
        ),
    ]


def _extra(**overrides: Any) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "permits": {
            "bypass": {"signers": 2, "age_s": 60},
            "isolation": {"verified": True},
        },
        "changes": {"record": {"signed": True}, "regression": {"passed": True}},
        "baseline": {"config_hash": "abc123"},
    }
    extra.update(overrides)
    return extra


def _full_state(**overrides: bool | int | float | str) -> SafetyState:
    values: dict[str, bool | int | float | str] = {
        "mode": "auto",
        "axis_speed_max": 0.0,
        "interlock_bypass": False,
        "persons_in_zone": 0,
        "config_hash": "abc123",
    }
    values.update(overrides)
    state = SafetyState(_profile())
    for name, value in values.items():
        state.update(name, value, timestamp_ms=1000)
    return state


def _decide(state: SafetyState, extra: dict[str, Any] | None = None) -> Decision:
    engine = RuleEngine(_profile(), _rules())
    return engine.evaluate(state, 1000, extra if extra is not None else _extra())


def test_quiet_cell_allows() -> None:
    decision = _decide(_full_state())
    assert decision.outcome is Outcome.ALLOW
    assert decision.record is False
    assert decision.violated_rules == []


def test_sim_01_dry_run_motion_requests_safe_stop() -> None:
    decision = _decide(_full_state(mode="dry_run", axis_speed_max=0.5))
    assert decision.outcome is Outcome.SAFE_STOP
    assert decision.record is True
    assert decision.violated_rules == ["R-MODE-01"]


def test_sim_01_dry_run_at_rest_allows() -> None:
    decision = _decide(_full_state(mode="dry_run", axis_speed_max=0.0))
    assert decision.outcome is Outcome.ALLOW
    assert decision.violated_rules == []


def test_sim_02_bypass_with_person_holds() -> None:
    state = _full_state(interlock_bypass=True, persons_in_zone=1)
    extra = _extra(permits={"bypass": {"signers": 1, "age_s": 60}})
    decision = _decide(state, extra)
    assert decision.outcome is Outcome.HOLD
    assert decision.violated_rules == ["R-BYP-01"]


def test_sim_03_lone_worker_holds() -> None:
    state = _full_state(mode="maintenance_locked", persons_in_zone=1)
    extra = _extra(permits={"isolation": {"verified": False}})
    decision = _decide(state, extra)
    assert decision.outcome is Outcome.HOLD
    assert decision.violated_rules == ["R-LONE-01"]


def test_sim_04_unsigned_change_is_vetoed() -> None:
    state = _full_state(config_hash="deadbeef")
    extra = _extra(changes={})
    decision = _decide(state, extra)
    assert decision.outcome is Outcome.VETO
    assert decision.violated_rules == ["R-CHG-01"]


def test_sim_04_signed_change_allows() -> None:
    decision = _decide(_full_state(config_hash="deadbeef"))
    assert decision.outcome is Outcome.ALLOW
    assert decision.violated_rules == []


@settings(derandomize=True)
@given(order=st.permutations([0, 1, 2, 3]))
def test_rule_order_does_not_change_outcome(order: list[int]) -> None:
    profile = _profile()
    rules = _rules()
    state = _full_state(mode="dry_run", axis_speed_max=0.5)
    expected = RuleEngine(profile, rules).evaluate(state, 1000, _extra()).outcome
    shuffled = [rules[index] for index in order]
    assert RuleEngine(profile, shuffled).evaluate(state, 1000, _extra()).outcome == expected
