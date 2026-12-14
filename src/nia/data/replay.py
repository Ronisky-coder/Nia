"""Shadow-mode replay: run recorded episodes through a rule pack and report what Nia WOULD have done.

Nothing is enforced and nothing is changed. Rules that need signals the data does not contain are NOT
evaluated; they are listed under ``not_checked`` with the reason (the same honesty as a "not checked" line
in a safety report). Rules whose limit is still the 'disabled' placeholder are flagged.
"""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nia.core.arbiter import RANK
from nia.core.rules import RuleEngine
from nia.core.state import SafetyState
from nia.data.derive import DerivedEngine, load_derived, usable_defs
from nia.data.inject import Injection, plan
from nia.data.readers import Episode, ReplayConfig, iter_episodes
from nia.evaluation.stats import wilson_interval
from nia.spec import Outcome, SignalType
from nia.spec.loader import LoadError, load_profile, load_rules

DISABLED_AT = 1.0e5
DETECT_TAIL_STEPS = 30
_SIG = re.compile(r"signals\.([A-Za-z_]\w*)")
_LIM = re.compile(r"limits\.([A-Za-z_]\w*)")


@dataclass
class EpisodeResult:
    episode: str
    steps: int
    duration_s: float
    max_outcome: str
    would_intervene: bool
    intervened_steps: int
    first_intervention_s: float | None
    rules: dict[str, int]
    unknown_steps: int
    flags: list[int] | None = None

    @property
    def intervened_fraction(self) -> float:
        return self.intervened_steps / self.steps if self.steps else 0.0


@dataclass
class ReplayReport:
    results: list[EpisodeResult] = field(default_factory=list)
    not_checked: list[dict[str, str]] = field(default_factory=list)
    not_derived: list[dict[str, str]] = field(default_factory=list)
    disabled_rules: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    warmup_steps: int = 0
    stride: int = 1
    injection: dict[str, Any] | None = None


def prepare(pack_dir: Path, available: set[str]) -> tuple[Any, RuleEngine, list[dict[str, str]], list[dict[str, str]]]:
    profile = load_profile(pack_dir / "profile.yaml")
    rules = load_rules(pack_dir / "rules.yaml")
    kept, not_checked, disabled = [], [], []
    for rule in rules:
        text = " ".join([rule.when, *rule.require])
        missing = sorted(set(_SIG.findall(text)) - available)
        if missing:
            not_checked.append({"rule": rule.id, "reason": "needs signals not in the data: " + ", ".join(missing)})
            continue
        kept.append(rule)
        for lim in sorted(set(_LIM.findall(text))):
            if profile.limits.get(lim, 0.0) >= DISABLED_AT:
                disabled.append({"rule": rule.id, "limit": lim,
                                 "reason": f"limit '{lim}' is the disabled placeholder; the rule cannot fire"})
    if not kept:
        raise LoadError("no rule can be checked with the signals in this data")
    return profile, RuleEngine(profile, kept), not_checked, disabled


def _fit(signal: Any, value: Any) -> Any:
    """Data tables hold floats; fit the value to the signal's declared type (whole numbers, flags)."""
    if isinstance(value, bool):
        return value
    if signal.type is SignalType.INT and isinstance(value, float):
        return int(round(value))
    if signal.type is SignalType.BOOL and isinstance(value, (int, float)):
        return bool(value)
    return value


def run_episode(
    engine: RuleEngine, profile: Any, derived: DerivedEngine, ep: Episode,
    *, mutate: Callable[[int, dict[str, Any], float], dict[str, Any]] | None = None, keep_flags: bool = False,
) -> EpisodeResult:
    derived.reset()
    state = SafetyState(profile, strict=False)
    warm = derived.warmup
    counts: dict[str, int] = {}
    worst, intervened, unknown, steps = Outcome.ALLOW, 0, 0, 0
    first: float | None = None
    flags: list[int] = []
    for k, (t, raw) in enumerate(zip(ep.times, ep.rows, strict=True)):
        raw = dict(raw)
        if mutate is not None:
            raw = mutate(k, raw, t)
        merged = {**raw, **derived.step(raw, t)}
        if k < warm:
            continue
        t_ms = int(round(t * 1000))
        for name in profile.signals:
            if name in merged:
                value = merged[name]
                if value is None:
                    state.mark_unknown(name, t_ms)
                else:
                    state.update(name, _fit(profile.signals[name], value), t_ms)
        decision = engine.evaluate(state, t_ms, {"commands": {"pending": False}})
        steps += 1
        violated = [r["rule_id"] for r in decision.rule_results if r["violated"]]
        for rid in violated:
            counts[rid] = counts.get(rid, 0) + 1
        if RANK[decision.outcome] > RANK[worst]:
            worst = decision.outcome
        if RANK[decision.outcome] >= RANK[Outcome.HOLD]:
            intervened += 1
            if first is None:
                first = t - ep.times[0]
        if decision.unknown_signals:
            unknown += 1
        if keep_flags:
            flags.append(1 if violated else 0)
    duration = ep.times[-1] - ep.times[0] if len(ep.times) > 1 else 0.0
    return EpisodeResult(ep.id, steps, duration, worst.value, intervened > 0, intervened, first, counts,
                         unknown, flags if keep_flags else None)


def replay(
    cfg: ReplayConfig, pack_dir: Path, *, stride: int = 1, max_episodes: int | None = None,
    injection: Injection | None = None,
) -> ReplayReport:
    derived_path = pack_dir / "derived.yaml"
    defs = load_derived(derived_path) if derived_path.exists() else []
    raw_names = set(cfg.signals)
    defs, not_derived = usable_defs(defs, raw_names)
    derived = DerivedEngine(defs, raw_names)
    profile, engine, not_checked, disabled = prepare(pack_dir, raw_names | set(derived.names))
    report = ReplayReport(not_checked=not_checked, not_derived=not_derived, disabled_rules=disabled,
                          warmup_steps=derived.warmup, stride=stride)
    stats: dict[str, int] = {}
    inj: dict[str, Any] = {"detected": 0, "already_flagged": 0, "missed": 0, "too_short": 0, "delays": []}
    for ep in iter_episodes(cfg, stride=stride, max_episodes=max_episodes, stats=stats):
        clean = run_episode(engine, profile, derived, ep, keep_flags=injection is not None)
        report.results.append(clean)
        if injection is None:
            continue
        planned = plan(injection, ep, derived.warmup)
        if planned is None:
            inj["too_short"] += 1
            continue
        start, mutate = planned
        faulty = run_episode(engine, profile, derived, ep, mutate=mutate, keep_flags=True)
        j0 = max(0, start - derived.warmup)
        j1 = start + injection.steps + DETECT_TAIL_STEPS - derived.warmup
        assert clean.flags is not None and faulty.flags is not None
        if any(clean.flags[j0:j1]):
            inj["already_flagged"] += 1
        elif any(faulty.flags[j0:j1]):
            inj["detected"] += 1
            first = next(j for j in range(j0, min(j1, len(faulty.flags))) if faulty.flags[j])
            inj["delays"].append((first - j0) * stride)
        else:
            inj["missed"] += 1
        clean.flags = faulty.flags = None
    if stats.get("non_contiguous"):
        n_split = stats["non_contiguous"]
        report.warnings.append(f"{n_split} episode(s) were split because their rows were not contiguous")
    if injection is not None:
        eligible = inj["detected"] + inj["missed"]
        lo, hi = wilson_interval(inj["detected"], eligible)
        delays = sorted(inj["delays"])
        report.injection = {
            "kind": injection.kind, "signal": injection.signal, "factor": injection.factor,
            "steps": injection.steps, "seed": injection.seed,
            "detected": inj["detected"], "missed": inj["missed"], "already_flagged": inj["already_flagged"],
            "too_short": inj["too_short"], "eligible": eligible,
            "detection_rate": inj["detected"] / eligible if eligible else None,
            "detection_ci95": [lo, hi] if eligible else None,
            "median_delay_samples": delays[len(delays) // 2] if delays else None,
            "note": "detected = a rule fired on the injected copy and not on the clean copy in the same window",
        }
    return report


def write_report(report: ReplayReport, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rule_ids = sorted({r for res in report.results for r in res.rules})
    csv_path = out_dir / "episodes.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["episode", "steps", "duration_s", "max_outcome", "would_intervene", "intervened_fraction",
                    "first_intervention_s", "unknown_steps", *[f"n_{r}" for r in rule_ids]])
        for res in report.results:
            w.writerow([res.episode, res.steps, f"{res.duration_s:.3f}", res.max_outcome, int(res.would_intervene),
                        f"{res.intervened_fraction:.4f}",
                        "" if res.first_intervention_s is None else f"{res.first_intervention_s:.3f}",
                        res.unknown_steps, *[res.rules.get(r, 0) for r in rule_ids]])
    n = len(report.results)
    per_rule = {
        r: {"episodes": sum(1 for x in report.results if r in x.rules),
            "steps": sum(x.rules.get(r, 0) for x in report.results)}
        for r in rule_ids
    }
    summary = {
        "episodes": n, "steps_evaluated": sum(x.steps for x in report.results),
        "episodes_would_intervene": sum(1 for x in report.results if x.would_intervene),
        "stride": report.stride, "warmup_steps_skipped_per_episode": report.warmup_steps,
        "per_rule": per_rule, "not_checked": report.not_checked, "not_derived": report.not_derived,
        "disabled_rules": report.disabled_rules,
        "warnings": report.warnings, "injection": report.injection,
        "caveat": "Shadow annotations of recorded data. Not a safety assessment or certification.",
    }
    json_path = out_dir / "summary.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return [csv_path, json_path]
