"""Calibrate typical envelopes from data, with an episode-level split.

Thresholds are measured on one set of episodes (calibration) and checked on a different set (evaluation),
split by a stable hash of the episode id, so the numbers are not tuned to the data they are tested on.
Output is labelled ``measured``. Dataset-derived limits describe the recorded robot under the recorded
conditions (for example one arm under human control); they are NOT general safety limits.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from nia.data.derive import DerivedEngine, load_derived, usable_defs
from nia.data.readers import ReplayConfig, iter_episodes
from nia.evaluation.stats import bootstrap_ci
from nia.spec.loader import LoadError


def split_of(episode_id: str, seed: int, ratio: float) -> str:
    h = int(hashlib.sha256(f"{seed}:{episode_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "calibration" if h < ratio else "evaluation"


class Reservoir:
    """Uniform random sample of a stream (algorithm R), so huge datasets fit in memory."""

    def __init__(self, k: int, seed: int) -> None:
        self.k, self.n = k, 0
        self.items: list[float] = []
        self._rng = random.Random(seed)

    def add(self, x: float) -> None:
        self.n += 1
        if len(self.items) < self.k:
            self.items.append(x)
        else:
            j = self._rng.randrange(self.n)
            if j < self.k:
                self.items[j] = x


def percentile(sorted_values: Sequence[float], q: float) -> float:
    if not sorted_values:
        return float("nan")
    pos = (len(sorted_values) - 1) * q / 100.0
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _series(cfg: ReplayConfig, pack_dir: Path | None, derived_path: Path | None) -> tuple[DerivedEngine, list[str]]:
    path = derived_path or (pack_dir / "derived.yaml" if pack_dir else None)
    defs = load_derived(path) if path and path.exists() else []
    defs, _ = usable_defs(defs, set(cfg.signals))
    eng = DerivedEngine(defs, set(cfg.signals))
    return eng, eng.names + list(cfg.signals)


def calibrate(
    cfg: ReplayConfig, signals: Sequence[str], *, pack_dir: Path | None = None, derived_path: Path | None = None,
    percentiles: Sequence[float] = (95.0, 99.0, 99.9), ratio: float = 0.5, seed: int = 0, stride: int = 1,
    max_episodes: int | None = None, reservoir: int = 200_000,
) -> dict[str, Any]:
    eng, available = _series(cfg, pack_dir, derived_path)
    unknown = [s for s in signals if s not in available]
    if unknown:
        raise LoadError(f"signals not in the data or derived definitions: {', '.join(unknown)}")
    pools = {s: Reservoir(reservoir, seed) for s in signals}
    ep_max: dict[str, list[float]] = {s: [] for s in signals}
    n_cal = 0

    def values_of(ep: Any) -> dict[str, list[float]]:
        eng.reset()
        out: dict[str, list[float]] = {s: [] for s in signals}
        for k, (t, raw) in enumerate(zip(ep.times, ep.rows, strict=True)):
            merged = {**raw, **eng.step(raw, t)}
            if k < eng.warmup:
                continue
            for s in signals:
                v = merged.get(s)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out[s].append(float(v))
        return out

    total_bytes = sum(p.stat().st_size for p in cfg.files)
    names = sorted(p.name for p in cfg.files)
    # pass 1: calibration episodes only
    for ep in iter_episodes(cfg, stride=stride, max_episodes=max_episodes,
                            episode_filter=lambda i: split_of(i, seed, ratio) == "calibration"):
        n_cal += 1
        vals = values_of(ep)
        for s in signals:
            for v in vals[s]:
                pools[s].add(v)
            if vals[s]:
                ep_max[s].append(max(vals[s]))
    thresholds = {s: {str(p): percentile(sorted(pools[s].items), p) for p in percentiles} for s in signals}
    # pass 2: evaluation episodes only, streaming (nothing is held in memory)
    n_eval = 0
    ev_steps = {s: 0 for s in signals}
    ev_over = {s: {str(p): 0 for p in percentiles} for s in signals}
    ev_eps = {s: {str(p): 0 for p in percentiles} for s in signals}
    for ep in iter_episodes(cfg, stride=stride, max_episodes=max_episodes,
                            episode_filter=lambda i: split_of(i, seed, ratio) == "evaluation"):
        n_eval += 1
        vals = values_of(ep)
        for s in signals:
            ev_steps[s] += len(vals[s])
            for p, thr in thresholds[s].items():
                over = sum(1 for x in vals[s] if x > thr)
                ev_over[s][p] += over
                ev_eps[s][p] += 1 if over else 0
    out_signals: dict[str, Any] = {}
    for s in signals:
        sample = sorted(pools[s].items)
        emax = sorted(ep_max[s])
        ci = bootstrap_ci(emax, stat=lambda v: percentile(sorted(v), 95.0), n_resamples=300, seed=seed) if emax else (
            float("nan"), float("nan"))
        nan = float("nan")
        out_signals[s] = {
            "samples_seen": pools[s].n, "max": max(sample) if sample else None,
            "thresholds_per_sample": thresholds[s],
            "episode_max_p95": percentile(emax, 95.0) if emax else None,
            "episode_max_p95_ci95": list(ci),
            "evaluation": {
                "episodes": n_eval, "steps": ev_steps[s],
                "step_exceedance": {p: (ev_over[s][p] / ev_steps[s] if ev_steps[s] else nan) for p in thresholds[s]},
                "episode_exceedance": {p: (ev_eps[s][p] / n_eval if n_eval else nan) for p in thresholds[s]},
            },
        }
    counts = {"calibration": n_cal, "evaluation": n_eval}
    fingerprint = hashlib.sha256(json.dumps([[p.name, p.stat().st_size] for p in cfg.files]).encode()).hexdigest()
    return {
        "kind": "measured",
        "dataset": {"files": len(names), "bytes": total_bytes, "fingerprint": fingerprint},
        "split": {"ratio": ratio, "seed": seed, "method": "sha256(seed:episode_id)",
                  "calibration_episodes": counts["calibration"], "evaluation_episodes": counts["evaluation"]},
        "stride": stride, "warmup_steps": eng.warmup, "percentiles": list(percentiles),
        "signals": out_signals,
        "caveat": ("Measured on the recorded robot under the recorded conditions only. A typical envelope "
                   "(for alerts), not a safety limit. Hard limits come from the manufacturer or the design."),
    }


def limits_snippet(result: dict[str, Any], percentile_key: str = "99.0") -> str:
    lines = [
        "# MEASURED by `nia calibrate`. Typical envelope for ALERTS only; not a hard safety limit.",
        f"# Dataset fingerprint {result['dataset']['fingerprint'][:16]}; split seed {result['split']['seed']}; "
        f"{result['split']['calibration_episodes']} calibration / {result['split']['evaluation_episodes']} "
        "evaluation episodes.",
        "# Describes the recorded robot under the recorded conditions only.",
    ]
    for name, info in sorted(result["signals"].items()):
        value = info["thresholds_per_sample"].get(percentile_key)
        if value is not None and value == value:
            ex = info["evaluation"]["step_exceedance"].get(percentile_key)
            note = f"p{percentile_key.rstrip('0').rstrip('.')} of {info['samples_seen']} samples"
            if ex == ex and ex is not None:
                note += f"; evaluation exceedance {ex * 100:.2f}% of steps"
            lines.append(f"typical_{name}: {value:.6g}  # measured: {note}")
    return "\n".join(lines) + "\n"


def write_calibration(result: dict[str, Any], out_dir: Path, percentile_key: str = "99.0") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    j = out_dir / "calibration.json"
    j.write_text(json.dumps(result, indent=2, default=lambda o: None), encoding="utf-8")
    y = out_dir / "limits_measured.yaml"
    y.write_text(limits_snippet(result, percentile_key), encoding="utf-8")
    return [j, y]
