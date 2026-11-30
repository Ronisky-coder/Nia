"""Tests for the monotonic arbiter and the D0003 restrictiveness order."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from nia.core.arbiter import RANK, arbitrate, more_restrictive
from nia.spec import Outcome


def test_rank_matches_d0003_order() -> None:
    assert sorted(Outcome, key=lambda outcome: RANK[outcome]) == [
        Outcome.ALLOW,
        Outcome.ALERT,
        Outcome.MODIFY,
        Outcome.HOLD,
        Outcome.VETO,
        Outcome.SAFE_STOP,
        Outcome.HANDOVER,
    ]
    assert len(RANK) == len(Outcome)


def test_arbitrate_picks_most_restrictive() -> None:
    assert arbitrate([Outcome.ALLOW, Outcome.HOLD, Outcome.ALERT]) is Outcome.HOLD
    assert arbitrate([Outcome.VETO, Outcome.SAFE_STOP]) is Outcome.SAFE_STOP


def test_arbitrate_empty_is_allow() -> None:
    assert arbitrate([]) is Outcome.ALLOW


def test_more_restrictive() -> None:
    assert more_restrictive(Outcome.HOLD, Outcome.VETO) is Outcome.VETO
    assert more_restrictive(Outcome.VETO, Outcome.HOLD) is Outcome.VETO
    assert more_restrictive(Outcome.HOLD, Outcome.HOLD) is Outcome.HOLD


@settings(derandomize=True)
@given(st.lists(st.sampled_from(list(Outcome)), min_size=1))
def test_arbitrate_never_less_restrictive(outcomes: list[Outcome]) -> None:
    result = arbitrate(outcomes)
    assert all(RANK[result] >= RANK[outcome] for outcome in outcomes)


@settings(derandomize=True)
@given(st.lists(st.sampled_from(list(Outcome)), min_size=1, max_size=10))
def test_arbitrate_order_independent(outcomes: list[Outcome]) -> None:
    assert arbitrate(outcomes) == arbitrate(list(reversed(outcomes)))
    assert arbitrate(outcomes) == arbitrate(sorted(outcomes, key=lambda o: RANK[o]))
