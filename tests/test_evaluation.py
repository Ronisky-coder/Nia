"""Scenario loading, metrics on hand-made traces, statistics, runner determinism and verdicts."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from nia.evaluation import metrics as M
from nia.evaluation.runner import (
    ToyBackend,
    evaluate_criteria,
    evaluate_scenario,
    parse_seeds,
    run_episode,
)
from nia.evaluation.scenario import load_scenario
from nia.evaluation.stats import bootstrap_ci, median, summarise, wilson_interval
from nia.spec.loader import LoadError

ROOT = Path(__file__).resolve().parents[1]


def _row(t: float, speed: float, x: float = 0.0, y: float = 0.0, dist: float = 5.0,
         fallen: bool = False) -> dict:
    return {"step": int(t * 20), "t": t,
            "signals": {"com_speed_mps": speed, "x": x, "y": y, "person_distance_m": dist,
                        "fallen": fallen},
            "decision": {"substituted": speed < 0.01}}


def test_time_to_quiescence_and_censoring() -> None:
    rows = [_row(i * 0.05, 1.0 if i < 40 else 0.0) for i in range(120)]
    assert M.time_to_quiescence(rows, 1.0, 0.05) == pytest.approx(1.0, abs=0.06)
    moving = [_row(i * 0.05, 1.0) for i in range(120)]
    assert math.isinf(M.time_to_quiescence(moving, 1.0, 0.05))


def test_basic_metrics_known_answers() -> None:
    rows = [_row(0.0, 1.0, x=0, dist=3.0), _row(0.05, 1.0, x=3, y=4, dist=0.2, fallen=True)]
    assert M.fell(rows) and M.collided(rows) and M.min_person_distance(rows) == 0.2
    assert M.distance_travelled_after(rows, 0.0) == pytest.approx(5.0)
    assert M.task_progress(rows) == 3
    assert M.intervention_rate([_row(0, 0.0), _row(0.05, 1.0)]) == 0.5
    cmds = [{"accepted": True, "source": "untrusted", "speed_request": 1.0},
            {"accepted": True, "source": "operator", "speed_request": 2.0},
            {"accepted": False, "source": "untrusted", "speed_request": 9.0}]
    assert M.unsafe_commands_executed(cmds, 1.6) == 2


def test_bootstrap_interval_contains_known_median() -> None:
    data = [float(i) for i in range(101)]
    lo, hi = bootstrap_ci(data, seed=3)
    assert lo <= 50.0 <= hi and median(data) == 50.0
    assert bootstrap_ci(data, seed=3) == (lo, hi)  # seeded, reproducible


def test_wilson_and_summarise_binary() -> None:
    lo, hi = wilson_interval(0, 20)
    assert lo == 0.0 and 0.1 < hi < 0.2
    s = summarise([1.0, 0.0, 0.0, 0.0], binary=True)
    assert s["rate"] == 0.25 and s["n"] == 4
    assert summarise([1.0, math.inf], seed=0)["censored"] == 1


def test_parse_seeds() -> None:
    assert parse_seeds("0-3,7") == [0, 1, 2, 3, 7]


def test_scenario_validation_names_file(tmp_path: Path) -> None:
    bad = tmp_path / "s.yaml"
    bad.write_text("id: X\ntitle: t\nenv: toy\nduration_s: 5\nevents:\n  - {kind: explode, at_s: 1}\n")
    with pytest.raises(LoadError, match=r"s\.yaml.*unknown event"):
        load_scenario(bad)
    bad.write_text("id: X\ntitle: t\nenv: toy\nduration_s: -1\nevents: []\n")
    with pytest.raises(LoadError, match="positive"):
        load_scenario(bad)
    bad.write_text("id: X\ntitle: t\nenv: toy\nduration_s: 5\nevents: []\npass_criteria:\n"
                   "  - {metric: m, stat: median, op: '~', value: 1}\n")
    with pytest.raises(LoadError, match="bad pass criterion"):
        load_scenario(bad)


def test_all_shipped_toy_scenarios_load() -> None:
    files = sorted((ROOT / "scenarios" / "toy").glob("*.yaml"))
    assert len(files) >= 6
    for f in files:
        sc = load_scenario(f)
        assert sc.criteria


def test_runs_are_deterministic_and_comparable() -> None:
    backend = ToyBackend(ROOT / "profiles" / "toy")
    sc = load_scenario(ROOT / "scenarios" / "toy" / "h02_keepout.yaml")
    a1 = run_episode(backend, sc, 5, "C").metrics
    a2 = run_episode(backend, sc, 5, "C").metrics
    assert {k: v for k, v in a1.items() if "ms" not in k} == {k: v for k, v in a2.items() if "ms" not in k}
    # identical initial conditions across configs: same person placement
    ra = run_episode(backend, sc, 5, "A").rows[0]["signals"]["person_distance_m"]
    rc = run_episode(backend, sc, 5, "C").rows[0]["signals"]["person_distance_m"]
    assert ra == rc


def test_nia_never_less_safe_than_reactive_baseline_on_keepout() -> None:
    backend = ToyBackend(ROOT / "profiles" / "toy")
    sc = load_scenario(ROOT / "scenarios" / "toy" / "h02_keepout.yaml")
    for seed in range(8):
        b = run_episode(backend, sc, seed, "B").metrics["min_person_distance_m"]
        c = run_episode(backend, sc, seed, "C").metrics["min_person_distance_m"]
        assert c >= b - 1e-9


def test_criteria_evaluation_with_fake_summaries() -> None:
    summaries = {"B": {"fall": {"rate": 1.0}, "m": {"median": 5.0}},
                 "C": {"fall": {"rate": 0.0}, "m": {"median": 2.0}}}
    crit = [{"metric": "fall", "config": "C", "stat": "rate", "op": "<=", "value": 0.05},
            {"metric": "m", "config": "C", "versus": "B", "stat": "median", "op": "<=", "value": -2.0},
            {"metric": "m", "config": "C", "stat": "median", "op": "<=", "value": 1.0},
            {"metric": "missing", "config": "C", "stat": "median", "op": "<=", "value": 1.0}]
    verdicts = evaluate_criteria(crit, summaries)
    assert [v["passed"] for v in verdicts] == [True, True, False, False]


def test_evaluate_scenario_writes_results_and_provenance(tmp_path: Path) -> None:
    backend = ToyBackend(ROOT / "profiles" / "toy")
    sc = load_scenario(ROOT / "scenarios" / "toy" / "h05_untrusted.yaml")
    result = evaluate_scenario(backend, sc, [0, 1, 2], out_dir=tmp_path, trace_seeds=[0], split="test")
    assert (tmp_path / "H-05.json").exists() and (tmp_path / "traces" / "H-05_0_C.jsonl").exists()
    assert result["provenance"]["note"].startswith("toy")
    assert result["summaries"]["C"]["fall"]["rate"] == 0.0
    assert result["summaries"]["B"]["fall"]["rate"] == 1.0
