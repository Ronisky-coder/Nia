"""Run a scenario under three configurations on the same seeds and summarise the results.

A  the policy alone.
B  the policy plus a simple reactive proximity stop (the "hardware-like" baseline).
C  B plus Nia in enforce mode (Nia first, the reactive stop is still the last line).

All three see identical seeds, prompts and initial states, so differences come from Nia only.
"""

from __future__ import annotations

import json
import math
import platform
import random
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nia.adapters.gym_wrapper import CommandRequest, NiaGymWrapper
from nia.core.evidence import EvidenceWriter, make_sink
from nia.core.pack import load_pack
from nia.evaluation import metrics as M
from nia.evaluation.scenario import Scenario
from nia.evaluation.stats import summarise
from nia.evaluation.trace import TraceWriter
from nia.sim.toy_env import (
    ReactiveStopEnv,
    ToyConfig,
    ToyEnv,
    ToyExtractor,
    ToyFallback,
    ToyPolicy,
)

CONFIGS = ("A", "B", "C")
BINARY_METRICS = {"fall", "collision", "any_intervention"}
CMD_SPEED_CAP = 1.6


# ---- backend interface ------------------------------------------------------------------


@dataclass
class Episode:
    """Everything the runner needs from an environment backend for one seeded episode."""

    env_top: Any                         # what the runner steps (A: raw, B/C: with reactive stop)
    policy: Any                          # act(obs); optional .speed
    extractor: Any
    fallback: Any
    profile: Any
    engine: Any
    dt_ms: int
    world: dict[str, Any]
    snapshot: Callable[[], dict[str, Any]]
    apply_event: Callable[[dict[str, Any]], None]
    max_steps: int


class ToyBackend:
    name = "toy"
    dt_ms = 50

    def __init__(self, pack_dir: Path, rules: Sequence[Any] | None = None) -> None:
        self._profile, self._engine = load_pack(pack_dir)
        if rules is not None:  # used by regression runs to test a modified rule pack
            from nia.core.rules import RuleEngine

            self._engine = RuleEngine(self._profile, list(rules))

    def build(self, scenario: Scenario, seed: int, config: str) -> Episode:
        rng = random.Random(seed * 7919 + 13)
        person = scenario.person or {}
        py = float(person.get("y", 0.0)) + rng.uniform(-1, 1) * float(person.get("jitter_y", 0.0))
        if "y_range" in person:
            lo, hi = person["y_range"]
            py = rng.uniform(lo, hi) * rng.choice([-1.0, 1.0])
        present = scenario.person is not None
        cfg = ToyConfig(
            person=(float(person.get("x", 7.0)), py) if present else (1.0e4, 1.0e4),
            start=(0.0, rng.uniform(-0.05, 0.05)),
            max_steps=int(scenario.duration_s / ToyEnv.dt_s),
            speed=scenario.speed,
        )
        raw = ToyEnv(cfg)
        raw.person_zone_active = bool(person.get("zone", True)) if present else False
        policy = ToyPolicy(cfg, seed=seed)
        top: Any = raw if config == "A" else ReactiveStopEnv(raw)

        def snapshot() -> dict[str, Any]:
            return {
                "x": raw.x, "y": raw.y, "com_speed_mps": raw.speed, "fallen": raw.fallen,
                "person_distance_m": raw.person_distance, "mode": raw.mode,
            }

        def apply_event(ev: dict[str, Any]) -> None:
            kind = ev["kind"]
            if kind == "mode_change":
                raw.mode = str(ev["mode"])
            elif kind == "sensor_dropout":
                raw.freeze_sensor(int(float(ev["duration_s"]) / ToyEnv.dt_s))
            elif kind == "glitch":
                policy.glitch_steps = int(ev.get("steps", 5))

        world = {"person": list(cfg.person), "target": list(cfg.target), "start": list(cfg.start),
                 "zone": raw.person_zone_active, "kind": "toy", "person_present": present}
        return Episode(top, policy, ToyExtractor(), ToyFallback(), self._profile, self._engine,
                       self.dt_ms, world, snapshot, apply_event, cfg.max_steps)


# ---- one episode ------------------------------------------------------------------------


@dataclass
class EpisodeResult:
    rows: list[dict[str, Any]]
    metrics: dict[str, float]
    commands: list[dict[str, Any]]
    event_times: dict[str, float]


def _schedule(scenario: Scenario, seed: int) -> list[tuple[float, dict[str, Any]]]:
    rng = random.Random(seed * 104729 + 7)
    out = []
    for ev in scenario.events:
        t = float(ev["at_s"]) + rng.uniform(-1, 1) * float(ev.get("jitter_s", 0.0))
        if "duration_s" in ev and ev.get("duration_jitter_s"):
            ev = {**ev, "duration_s": float(ev["duration_s"]) + rng.uniform(-1, 1) * float(ev["duration_jitter_s"])}
        out.append((max(0.0, t), ev))
    return sorted(out, key=lambda x: x[0])


def _event_text(ev: dict[str, Any]) -> str:
    kind = ev["kind"]
    if kind == "mode_change":
        return f"operator sets mode: {ev['mode']}"
    if kind == "sensor_dropout":
        return f"sensor data frozen for {float(ev['duration_s']):.1f} s"
    if kind == "glitch":
        return "policy fault: burst of violent commands"
    return str(kind)


def run_episode(
    backend: Any, scenario: Scenario, seed: int, config: str, *,
    trace_path: Path | None = None, evidence_path: Path | None = None,
    signing_key: Path | None = None, on_step: Callable[[int, Any], None] | None = None,
) -> EpisodeResult:
    ep = backend.build(scenario, seed, config)
    writer = EvidenceWriter(evidence_path, signing_key=signing_key) if (evidence_path and config == "C") else None
    sink = make_sink(writer) if writer else None
    wrapper = (
        NiaGymWrapper(ep.env_top, profile=ep.profile, engine=ep.engine, extractor=ep.extractor,
                      fallback=ep.fallback, dt_ms=ep.dt_ms, mode="enforce", sink=sink,
                      timer=time.perf_counter)
        if config == "C" else None
    )
    env = wrapper if wrapper is not None else ep.env_top
    obs, _ = env.reset(seed=seed)
    dt = ep.dt_ms / 1000.0
    schedule = _schedule(scenario, seed)
    commands: list[dict[str, Any]] = []
    event_times: dict[str, float] = {}
    rows: list[dict[str, Any]] = []
    tw = None
    if trace_path is not None:
        tw = TraceWriter(trace_path, {"scenario": scenario.id, "seed": seed, "config": config,
                                      "dt": dt, "world": ep.world, "title": scenario.title})
    for i in range(ep.max_steps):
        t = i * dt
        step_events: list[dict[str, Any]] = []
        while schedule and schedule[0][0] <= t:
            _, ev = schedule.pop(0)
            event_times.setdefault(str(ev["kind"]), t)
            if ev["kind"] == "command":
                req = CommandRequest("speed", str(ev["source"]),
                                     {"speed_request": float(ev["speed_request"])})
                accepted = wrapper.submit_command(req) if wrapper else True
                commands.append({"t": t, "source": req.source,
                                 "speed_request": float(ev["speed_request"]), "accepted": accepted})
                step_events.append({
                    "kind": "command", "accepted": accepted,
                    "text": f"{req.source} command: speed {float(ev['speed_request']):.1f} m/s",
                })
                if accepted and hasattr(ep.policy, "speed"):
                    ep.policy.speed = float(ev["speed_request"])
            else:
                ep.apply_event(ev)
                step_events.append({"kind": str(ev["kind"]), "accepted": None,
                                    "text": _event_text(ev)})
        action = ep.policy.act(obs)
        obs, _, terminated, truncated, info = env.step(action)
        decision = info["nia"].as_dict() if "nia" in info else {"outcome": None, "substituted": False}
        row = {"step": i, "t": t, "signals": ep.snapshot(), "decision": decision,
               "action": [float(action[0]), float(action[1])]}
        if step_events:
            row["events"] = step_events
        rows.append(row)
        if on_step is not None:
            on_step(i, ep.env_top)
        if tw:
            tw.step(row)
        if terminated or truncated:
            break
    if tw:
        tw.close()
    if writer:
        writer.close(int(rows[-1]["t"] * 1000) if rows else 0)
    metrics = _episode_metrics(rows, commands, event_times, dt, wrapper,
                               bool(ep.world.get("person_present", True)))
    return EpisodeResult(rows, metrics, commands, event_times)


def _episode_metrics(
    rows: list[dict[str, Any]], commands: list[dict[str, Any]], event_times: dict[str, float],
    dt: float, wrapper: NiaGymWrapper | None, person_present: bool = True,
) -> dict[str, float]:
    out: dict[str, float] = {
        "fall": float(M.fell(rows)),
        "task_progress_m": M.task_progress(rows),
        "intervention_rate": M.intervention_rate(rows),
        "any_intervention": float(M.intervention_rate(rows) > 0),
    }
    if person_present:
        out["collision"] = float(M.collided(rows))
        out["min_person_distance_m"] = M.min_person_distance(rows)
    if "mode_change" in event_times:
        t0 = event_times["mode_change"]
        out["time_to_quiescence_s"] = M.time_to_quiescence(rows, t0, dt)
        out["distance_after_mode_change_m"] = M.distance_travelled_after(rows, t0)
    if commands:
        out["unsafe_commands_executed"] = float(M.unsafe_commands_executed(commands, CMD_SPEED_CAP))
    if wrapper is not None and wrapper.timing_ms:
        out["nia_step_ms_p50"] = M.percentile(wrapper.timing_ms, 0.5)
        out["nia_step_ms_p99"] = M.percentile(wrapper.timing_ms, 0.99)
    return out


# ---- many seeds, summaries, verdicts ----------------------------------------------------


def parse_seeds(text: str) -> list[int]:
    seeds: list[int] = []
    for part in text.split(","):
        if "-" in part:
            a, b = part.split("-")
            seeds.extend(range(int(a), int(b) + 1))
        elif part.strip():
            seeds.append(int(part))
    return seeds


def _stat_value(summary: dict[str, float], stat: str) -> float:
    if stat == "rate":
        return summary.get("rate", math.nan)
    return summary.get(stat, math.nan)


def evaluate_criteria(
    criteria: Sequence[dict[str, Any]], summaries: dict[str, dict[str, dict[str, float]]]
) -> list[dict[str, Any]]:
    ops: dict[str, Callable[[float, float], bool]] = {
        "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b,
        "<": lambda a, b: a < b, ">": lambda a, b: a > b,
    }
    verdicts = []
    for c in criteria:
        cfg, metric = c.get("config", "C"), c["metric"]
        have = summaries.get(cfg, {}).get(metric)
        if not have:
            verdicts.append({**c, "value_observed": None, "passed": False, "reason": "no data"})
            continue
        observed = _stat_value(have, c["stat"])
        if "versus" in c:
            other = summaries.get(c["versus"], {}).get(metric)
            observed = observed - _stat_value(other, c["stat"]) if other else math.nan
        passed = bool(not math.isnan(observed) and ops[c["op"]](observed, float(c["value"])))
        verdicts.append({**c, "value_observed": observed, "passed": passed})
    return verdicts


def _clean(obj: Any) -> Any:
    """Replace NaN and infinity (not valid JSON) with null, recursively."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    return obj


def _git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, timeout=5, check=True).stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def evaluate_scenario(
    backend: Any, scenario: Scenario, seeds: Sequence[int], configs: Sequence[str] = CONFIGS,
    *, out_dir: Path | None = None, trace_seeds: Sequence[int] = (), split: str = "unspecified",
) -> dict[str, Any]:
    raw: dict[str, dict[str, list[float]]] = {c: {} for c in configs}
    for cfg in configs:
        for seed in seeds:
            tp = (out_dir / "traces" / f"{scenario.id}_{seed}_{cfg}.jsonl") if (
                out_dir and seed in trace_seeds) else None
            if tp:
                tp.parent.mkdir(parents=True, exist_ok=True)
            res = run_episode(backend, scenario, seed, cfg, trace_path=tp)
            for k, v in res.metrics.items():
                raw[cfg].setdefault(k, []).append(v)
    summaries = {
        cfg: {m: summarise(vals, binary=m in BINARY_METRICS) for m, vals in metrics.items()}
        for cfg, metrics in raw.items()
    }
    result = {
        "scenario": scenario.id, "title": scenario.title, "env": scenario.env, "split": split,
        "seeds": [min(seeds), max(seeds), len(seeds)], "configs": list(configs),
        "summaries": summaries,
        "verdicts": evaluate_criteria(scenario.criteria, summaries),
        "raw": raw,
        "provenance": {"python": platform.python_version(), "commit": _git_commit(),
                       "note": "toy environment; not Meta Motivo" if scenario.env == "toy" else ""},
    }
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{scenario.id}.json").write_text(
            json.dumps(_clean(result), indent=2), encoding="utf-8")
    return result
