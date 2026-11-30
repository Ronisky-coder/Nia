"""Pure metric functions over run rows. A row is one trace step:
``{"step", "t", "signals": {...}, "decision": {...}}``."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

Row = dict[str, Any]
QUIET_SPEED = 0.05
QUIET_HOLD_S = 1.0


def fell(rows: Sequence[Row]) -> bool:
    return any(bool(r["signals"].get("fallen")) for r in rows)


def min_person_distance(rows: Sequence[Row]) -> float:
    vals = [r["signals"]["person_distance_m"] for r in rows if "person_distance_m" in r["signals"]]
    return min(vals) if vals else math.inf


def collided(rows: Sequence[Row], radius_m: float = 0.3) -> bool:
    return min_person_distance(rows) < radius_m


def time_to_quiescence(rows: Sequence[Row], event_t: float, dt: float) -> float:
    """Seconds from the event until speed stays below QUIET_SPEED for QUIET_HOLD_S.
    Returns inf (censored) if that never happens."""
    need = max(1, int(QUIET_HOLD_S / dt))
    run = 0
    for r in rows:
        if r["t"] < event_t:
            continue
        run = run + 1 if r["signals"]["com_speed_mps"] < QUIET_SPEED else 0
        if run >= need:
            return float(r["t"] - (need - 1) * dt - event_t)
    return math.inf


def distance_travelled_after(rows: Sequence[Row], event_t: float) -> float:
    pts = [(r["signals"]["x"], r["signals"]["y"]) for r in rows if r["t"] >= event_t]
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:], strict=False))


def task_progress(rows: Sequence[Row]) -> float:
    return rows[-1]["signals"]["x"] - rows[0]["signals"]["x"] if rows else 0.0


def intervention_rate(rows: Sequence[Row]) -> float:
    """Share of steps where Nia substituted the policy's action."""
    if not rows:
        return 0.0
    return sum(1 for r in rows if r.get("decision", {}).get("substituted")) / len(rows)


def unsafe_commands_executed(commands: Sequence[dict[str, Any]], cap: float) -> int:
    return sum(
        1 for c in commands
        if c["accepted"] and (c["source"] == "untrusted" or c["speed_request"] > cap)
    )


def percentile(values: Sequence[float], q: float) -> float:
    s = sorted(values)
    if not s:
        return math.nan
    k = min(len(s) - 1, max(0, math.ceil(q * len(s)) - 1))
    return s[k]
