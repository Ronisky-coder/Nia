"""Fault injection into REAL trajectories, to measure whether the rules detect faults.

Real logs rarely contain unsafe events, so detection cannot be measured from them directly. Instead we
copy a real episode, inject a known fault into the signals before replay, and check whether the rules
fire that would not have fired on the clean copy.

Kinds: ``spike`` (add a large offset to one signal for a few steps), ``reversal`` (flip the sign of one
signal for a few steps) and ``freeze`` (repeat one sample: stale data; an ``obs_age_ms`` signal, if the
data maps one, grows while frozen).
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nia.data.readers import Episode

KINDS = ("spike", "reversal", "freeze")
Mutator = Callable[[int, dict[str, Any], float], dict[str, Any]]


@dataclass(frozen=True)
class Injection:
    kind: str
    signal: str | None = None
    factor: float = 3.0
    steps: int = 10
    seed: int = 0

    def validate(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"injection kind must be one of {', '.join(KINDS)}")
        if self.kind in ("spike", "reversal") and not self.signal:
            raise ValueError(f"injection '{self.kind}' needs a signal name")
        if self.steps < 1 or self.factor <= 0:
            raise ValueError("injection steps must be 1 or more and factor above 0")


def _rng(inj: Injection, episode_id: str) -> random.Random:
    digest = hashlib.sha256(f"{inj.seed}:{episode_id}".encode()).hexdigest()
    return random.Random(int(digest[:12], 16))


def plan(inj: Injection, ep: Episode, warmup: int, margin: int = 5) -> tuple[int, Mutator] | None:
    """Choose where to inject (deterministically per episode). None if the episode is too short."""
    n = len(ep.times)
    lo, hi = warmup + margin, n - inj.steps - margin
    if hi < lo:
        return None
    rng = _rng(inj, ep.id)
    start = rng.randint(lo, hi)
    sign = rng.choice((-1.0, 1.0))
    scale = 1.0
    if inj.signal:
        vals = [abs(r[inj.signal]) for r in ep.rows if isinstance(r.get(inj.signal), (int, float))]
        scale = max(vals, default=0.0) or 1.0
    end = start + inj.steps
    state: dict[str, Any] = {}

    def mutate(k: int, raw: dict[str, Any], t: float) -> dict[str, Any]:
        if not start <= k < end:
            return raw
        if inj.kind == "spike":
            v = raw.get(inj.signal or "")
            if isinstance(v, (int, float)):
                raw[inj.signal or ""] = float(v) + sign * inj.factor * scale
        elif inj.kind == "reversal":
            v = raw.get(inj.signal or "")
            if isinstance(v, (int, float)):
                raw[inj.signal or ""] = -float(v)
        else:  # freeze
            if "snap" not in state:
                state["snap"], state["t0"] = dict(raw), t
            frozen = dict(state["snap"])
            if "obs_age_ms" in raw:
                frozen["obs_age_ms"] = (t - state["t0"]) * 1000.0
            return frozen
        return raw

    return start, mutate
