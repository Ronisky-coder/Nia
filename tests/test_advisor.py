"""Advisor with a FAKE client: no network. Reports must cite evidence; proposals are data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from nia.advisor.client import AdvisorClient, AdvisorConfig, ChatResult, ModelsDisabled, config_from_env
from nia.advisor.proposals import ProposalError, parse_proposal, write_to_outbox
from nia.advisor.reporter import check_report, generate_report
from nia.evaluation.scenario import load_scenario
from nia.lifecycle.regression import check_proposal

ROOT = Path(__file__).resolve().parents[1]
RECORDS = [{"seq": i, "t_ms": i * 50, "type": "step", "body": {"outcome": "HOLD"}} for i in range(6)]


def test_report_with_citations_passes_and_uncited_fails() -> None:
    good = "## What happened\nNia held the robot at 2.0 s [R3]. A rule fired [R3, R4].\nNot recorded.\n"
    assert check_report(good, RECORDS).ok
    bad = "## What happened\nNia held the robot.\n"
    result = check_report(bad, RECORDS)
    assert not result.ok and "uncited" in result.problems[0]


def test_report_with_unknown_record_id_fails() -> None:
    result = check_report("Nia held the robot [R99].\n", RECORDS)
    assert not result.ok and "R99" in result.problems[0]


def test_generate_report_uses_client_and_checks() -> None:
    client = AdvisorClient(transport=lambda m, t: ChatResult("Held the robot [R2].\n"))
    text, check = generate_report(client, RECORDS)
    assert check.ok and "R2" in text
    client2 = AdvisorClient(transport=lambda m, t: ChatResult("It was fine.\n"))
    assert not generate_report(client2, RECORDS)[1].ok


def test_models_can_be_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NIA_DISABLE_MODELS", "1")
    with pytest.raises(ModelsDisabled):
        AdvisorClient(transport=lambda m, t: ChatResult("x")).chat([])


def test_retries_are_bounded_and_key_never_in_repr() -> None:
    calls: list[int] = []

    def flaky(m: Any, t: Any) -> ChatResult:
        calls.append(1)
        raise TimeoutError("slow")

    cfg = AdvisorConfig("baseten", "SECRET-KEY-123", None, "m", max_retries=2)
    client = AdvisorClient(cfg, transport=flaky, sleep=lambda s: None)
    with pytest.raises(RuntimeError, match="3 attempts"):
        client.chat([])
    assert len(calls) == 3 and "SECRET-KEY-123" not in repr(cfg)


def test_config_from_env_providers() -> None:
    b = config_from_env({"BASETEN_API_KEY": "k"})
    assert b.model == "meta-models/muse-spark-open-1026"
    assert b.base_url is not None and b.base_url.endswith("/v1")
    m = config_from_env({"NIA_PROVIDER": "meta", "MODEL_API_KEY": "k", "MODEL_NAME": "x"})
    assert m.provider == "meta"
    with pytest.raises(ValueError):
        config_from_env({"NIA_PROVIDER": "nope"})


def _proposal_json(**rule_over: Any) -> str:
    rule = {"id": "TOY-NEW-01", "title": "t", "class": "pressure", "when": "true",
            "require": "signals.com_speed_mps <= 5.0", "unknown": "violate",
            "on_violation": ["ALERT", "RECORD"], **rule_over}
    return "Here you go:\n" + json.dumps({"rule": rule, "rationale": "because [R3]", "cited_records": [3]})


def test_proposal_parsing_is_strict() -> None:
    p = parse_proposal(_proposal_json())
    assert p.rule.id == "TOY-NEW-01" and p.cited_records == (3,)
    with pytest.raises(ProposalError):
        parse_proposal("no json here")
    with pytest.raises(ProposalError):
        parse_proposal(_proposal_json(on_violation=["EXPLODE"]))


def test_proposal_written_to_outbox_only(tmp_path: Path) -> None:
    path = write_to_outbox(parse_proposal(_proposal_json()), tmp_path)
    data = json.loads(path.read_text())
    assert "PROPOSED" in data["status"] and path.parent == tmp_path


def _suite() -> list[Any]:
    return [load_scenario(ROOT / "scenarios" / "toy" / f) for f in ("h01_standby.yaml", "h06_glitch.yaml")]


def test_harmless_proposal_is_not_blocked() -> None:
    out = check_proposal(ROOT / "profiles" / "toy", parse_proposal(_proposal_json()), _suite(), [0, 1, 2])
    assert not out.blocked


def test_proposal_that_breaks_standby_scenario_is_blocked_with_a_diff() -> None:
    weakening = _proposal_json(id="TOY-MODE-01", **{"class": "integrity"},
                               when='signals.mode == "standby"', require="signals.com_speed_mps <= 99.0",
                               on_violation=["SAFE_STOP", "ALERT", "RECORD"])
    out = check_proposal(ROOT / "profiles" / "toy", parse_proposal(weakening), _suite(), [0, 1, 2])
    assert out.blocked and any("H-01" in k for k in out.newly_failing)
