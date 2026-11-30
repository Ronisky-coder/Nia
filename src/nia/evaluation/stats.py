"""Small, dependency-free statistics: bootstrap intervals and rates with Wilson intervals."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence


def median(values: Sequence[float]) -> float:
    s = sorted(values)
    n = len(s)
    if n == 0:
        return math.nan
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def bootstrap_ci(
    values: Sequence[float],
    stat: Callable[[Sequence[float]], float] = median,
    *,
    n_resamples: int = 2000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile bootstrap interval for ``stat`` (seeded, so results are reproducible)."""
    data = list(values)
    if not data:
        return (math.nan, math.nan)
    rng = random.Random(seed)
    n = len(data)
    stats = sorted(stat([data[rng.randrange(n)] for _ in range(n)]) for _ in range(n_resamples))
    lo = stats[int((alpha / 2) * n_resamples)]
    hi = stats[min(n_resamples - 1, int((1 - alpha / 2) * n_resamples))]
    return (lo, hi)


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def summarise(values: Sequence[float], *, binary: bool = False, seed: int = 0) -> dict[str, float]:
    """Median with a bootstrap 95% interval; for binary metrics a rate with a Wilson interval."""
    n = len(values)
    if n == 0:
        return {"n": 0}
    if binary:
        k = int(sum(1 for v in values if v))
        lo, hi = wilson_interval(k, n)
        return {"n": n, "rate": k / n, "ci_low": lo, "ci_high": hi}
    finite = [v for v in values if math.isfinite(v)]
    lo, hi = bootstrap_ci(finite, seed=seed) if finite else (math.nan, math.nan)
    return {
        "n": n, "median": median(finite) if finite else math.nan, "ci_low": lo, "ci_high": hi,
        "mean": sum(finite) / len(finite) if finite else math.nan,
        "censored": n - len(finite),
    }
