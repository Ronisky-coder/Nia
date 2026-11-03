"""Regression for rule proposals: apply a proposal to a COPY of the rule pack, rerun the scenario
suite, and block it if any previously passing pre-registered criterion now fails."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nia.advisor.proposals import RuleProposal, proposals_to_rules
from nia.evaluation.runner import ToyBackend, evaluate_scenario
from nia.evaluation.scenario import Scenario
from nia.spec.loader import load_rules


@dataclass(frozen=True)
class RegressionOutcome:
    blocked: bool
    newly_failing: tuple[str, ...]
    newly_passing: tuple[str, ...]


def _key(scenario: str, v: dict[str, Any]) -> str:
    return f"{scenario}:{v['metric']}:{v['config']}:{v.get('versus', '')}:{v['stat']}{v['op']}{v['value']}"


def _verdict_map(results: Sequence[dict[str, Any]]) -> dict[str, bool]:
    return {_key(r["scenario"], v): bool(v["passed"]) for r in results for v in r["verdicts"]}


def run_suite(pack: Path, rules: Any, scenarios: Sequence[Scenario], seeds: Sequence[int]) -> dict[str, bool]:
    backend = ToyBackend(pack, rules)
    return _verdict_map([evaluate_scenario(backend, sc, seeds) for sc in scenarios])


def check_proposal(
    pack: Path, proposal: RuleProposal, scenarios: Sequence[Scenario], seeds: Sequence[int],
) -> RegressionOutcome:
    current = load_rules(pack / "rules.yaml")
    before = run_suite(pack, current, scenarios, seeds)
    after = run_suite(pack, proposals_to_rules(current, proposal), scenarios, seeds)
    worse = tuple(sorted(k for k, ok in before.items() if ok and not after.get(k, False)))
    better = tuple(sorted(k for k, ok in after.items() if ok and not before.get(k, False)))
    return RegressionOutcome(bool(worse), worse, better)
