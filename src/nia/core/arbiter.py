"""Arbiter: combine rule outcomes into the most restrictive one (D0003).

Order of increasing restrictiveness::

    ALLOW < ALERT < MODIFY < HOLD < VETO < SAFE_STOP < HANDOVER

The combined output is never less restrictive than any single rule result
(monotonic authority). The empty pack arbitrates to ALLOW.
"""

from __future__ import annotations

from collections.abc import Iterable

from nia.spec import Outcome

RANK: dict[Outcome, int] = {
    Outcome.ALLOW: 0,
    Outcome.ALERT: 1,
    Outcome.MODIFY: 2,
    Outcome.HOLD: 3,
    Outcome.VETO: 4,
    Outcome.SAFE_STOP: 5,
    Outcome.HANDOVER: 6,
}


def more_restrictive(first: Outcome, second: Outcome) -> Outcome:
    """Return the more restrictive of two outcomes (ties keep the first)."""
    return first if RANK[first] >= RANK[second] else second


def arbitrate(outcomes: Iterable[Outcome]) -> Outcome:
    """Return the most restrictive outcome. Order-independent; empty means ALLOW."""
    result = Outcome.ALLOW
    for outcome in outcomes:
        result = more_restrictive(result, outcome)
    return result
