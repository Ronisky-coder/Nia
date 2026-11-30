"""Nia as the top layer between a policy and a Gymnasium-style environment.

The policy proposes an action. Before it reaches the robot, Nia extracts safety signals,
evaluates the rule pack and decides, under tighten-only authority, whether to:

* pass the policy's action,
* substitute a safe fallback action (a hold, or a latched safe stop), or
* end the episode (handover to a human).

It can never invent any other action and never relaxes a limit. The wrapper is duck-typed
(``reset`` and ``step``) and does not import gymnasium, so Nia stays light and the same code
wraps a toy environment in CI and a MuJoCo humanoid in an example.

Time is simulated: ``t_ms = step_index * dt_ms``. The core never reads a wall clock.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from nia.core.arbiter import RANK
from nia.core.rules import RuleEngine
from nia.core.state import SafetyState
from nia.spec import MachineProfile, Outcome

WrapperMode = Literal["off", "shadow", "enforce"]


class Extractor(Protocol):
    """Environment-specific: turn raw state into the signals a profile declares."""

    def extract(
        self, env: Any, obs: Any, action: Any, t_ms: int, info: Mapping[str, Any]
    ) -> Mapping[str, Any]: ...


class FallbackPolicy(Protocol):
    """Supplied by the integrator: the safe action to take instead of the policy's."""

    def reset(self) -> None: ...

    def act(self, obs: Any) -> Any: ...


@dataclass(frozen=True)
class CommandRequest:
    """A request to change what the robot is asked to do (for example a new prompt)."""

    kind: str
    source: str
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StepDecision:
    """What Nia decided on one step. Attached to ``info["nia"]``."""

    t_ms: int
    outcome: Outcome
    rule_ids: tuple[str, ...]
    unknown_signals: tuple[str, ...]
    substituted: bool
    would_substitute: bool
    latched: bool
    holding: bool
    handover: bool
    extractor_fault: bool
    mode: WrapperMode

    def as_dict(self) -> dict[str, Any]:
        return {
            "t_ms": self.t_ms,
            "outcome": self.outcome.value,
            "rules": list(self.rule_ids),
            "unknown": list(self.unknown_signals),
            "substituted": self.substituted,
            "would_substitute": self.would_substitute,
            "latched": self.latched,
            "holding": self.holding,
            "handover": self.handover,
            "extractor_fault": self.extractor_fault,
        }


def _unpack_reset(out: Any) -> tuple[Any, dict[str, Any]]:
    if isinstance(out, tuple) and len(out) == 2 and isinstance(out[1], Mapping):
        return out[0], dict(out[1])
    return out, {}


def _unpack_step(out: Any) -> tuple[Any, Any, bool, bool, dict[str, Any]]:
    if len(out) == 5:
        obs, reward, terminated, truncated, info = out
        return obs, reward, bool(terminated), bool(truncated), dict(info)
    obs, reward, done, info = out
    return obs, reward, bool(done), False, dict(info)


class NiaGymWrapper:
    """Wrap an environment. ``mode`` is "off" (pass-through), "shadow" (decide and record but
    never intervene) or "enforce"."""

    def __init__(
        self,
        env: Any,
        *,
        profile: MachineProfile,
        engine: RuleEngine,
        extractor: Extractor,
        fallback: FallbackPolicy,
        dt_ms: int,
        mode: WrapperMode = "enforce",
        hysteresis_steps: int = 10,
        release_authorisers: tuple[str, ...] = ("operator",),
        sink: Callable[[dict[str, Any]], None] | None = None,
        timer: Callable[[], float] | None = None,
    ) -> None:
        self.env = env
        self._timer = timer
        self.timing_ms: list[float] = []
        self._profile = profile
        self._engine = engine
        self._extractor = extractor
        self._fallback = fallback
        self._dt_ms = dt_ms
        self._mode: WrapperMode = mode
        self._hysteresis = max(1, hysteresis_steps)
        self._authorisers = release_authorisers
        self._sink = sink
        self._ready = False
        self._state = SafetyState(profile, strict=False)
        self._step_idx = 0
        self._latched = False
        self._holding = False
        self._handover = False
        self._clear_steps = 0
        self._last_obs: Any = None
        self._last_info: dict[str, Any] = {}
        self._last_decision: StepDecision | None = None

    # -- passthrough ----------------------------------------------------------------------
    def __getattr__(self, name: str) -> Any:
        if name == "env":
            raise AttributeError(name)
        return getattr(self.env, name)

    # -- read-only views ------------------------------------------------------------------
    @property
    def mode(self) -> WrapperMode:
        return self._mode

    @property
    def latched(self) -> bool:
        return self._latched

    @property
    def holding(self) -> bool:
        return self._holding

    @property
    def last_decision(self) -> StepDecision | None:
        return self._last_decision

    @property
    def state(self) -> SafetyState:
        return self._state

    # -- gym API --------------------------------------------------------------------------
    def reset(self, **kwargs: Any) -> tuple[Any, dict[str, Any]]:
        obs, info = _unpack_reset(self.env.reset(**kwargs))
        self._state = SafetyState(self._profile, strict=False)
        self._step_idx = 0
        self._latched = self._holding = self._handover = False
        self._clear_steps = 0
        self._last_obs, self._last_info = obs, info
        self._last_decision = None
        self._fallback.reset()
        self._ready = True
        return obs, info

    def step(self, action: Any) -> tuple[Any, Any, bool, bool, dict[str, Any]]:
        if not self._ready:
            raise RuntimeError("call reset() before step()")
        t_ms = self._step_idx * self._dt_ms
        if self._mode == "off":
            obs, reward, terminated, truncated, info = _unpack_step(self.env.step(action))
            self._advance(obs, info)
            return obs, reward, terminated, truncated, info

        t0 = self._timer() if self._timer is not None else 0.0
        fault = self._extract(action, t_ms)
        decision = self._evaluate(t_ms, None)
        if self._timer is not None:
            self.timing_ms.append((self._timer() - t0) * 1000.0)
        outcome = decision.outcome
        if outcome is Outcome.HANDOVER:
            self._handover = True
        if outcome is Outcome.SAFE_STOP:
            self._latched = True
        if RANK[outcome] >= RANK[Outcome.HOLD]:
            self._holding = True
            self._clear_steps = 0
        elif self._holding:
            self._clear_steps += 1
            if self._clear_steps >= self._hysteresis:
                self._holding = False
        would = self._latched or self._holding or self._handover
        substituted = would and self._mode == "enforce"
        chosen = self._fallback.act(self._last_obs) if substituted else action

        obs, reward, terminated, truncated, info = _unpack_step(self.env.step(chosen))
        if self._handover and self._mode == "enforce":
            terminated = True
        step_decision = StepDecision(
            t_ms=t_ms,
            outcome=outcome,
            rule_ids=tuple(decision.violated_rules),
            unknown_signals=tuple(decision.unknown_signals),
            substituted=substituted,
            would_substitute=would,
            latched=self._latched,
            holding=self._holding,
            handover=self._handover,
            extractor_fault=fault,
            mode=self._mode,
        )
        self._last_decision = step_decision
        info["nia"] = step_decision
        if self._sink is not None:
            self._sink({"type": "step", "step": self._step_idx, **step_decision.as_dict()})
        self._advance(obs, info)
        return obs, reward, terminated, truncated, info

    # -- commands -------------------------------------------------------------------------
    def submit_command(self, request: CommandRequest) -> bool:
        """Evaluate a command request. Returns False when it is vetoed (enforce mode only)."""
        if self._mode == "off":
            return True
        t_ms = self._step_idx * self._dt_ms
        if self._latched or self._handover:
            would_accept = False
            reason = ["latched"]
        else:
            decision = self._evaluate(t_ms, request)
            vetoes = [
                str(r["rule_id"])
                for r in decision.rule_results
                if r["violated"] and r["outcome"] == Outcome.VETO.value
            ]
            would_accept = not vetoes
            reason = vetoes
        if self._sink is not None:
            self._sink({
                "type": "command", "t_ms": t_ms, "kind": request.kind,
                "source": request.source, "accepted": would_accept, "rules": reason,
                "mode": self._mode,
            })
        return would_accept if self._mode == "enforce" else True

    def release(self, authoriser: str) -> bool:
        """Unlatch a SAFE_STOP. Needs an authorised caller and a clear last decision."""
        granted = authoriser in self._authorisers and not self._handover
        if granted and self._latched:
            last = self._last_decision
            granted = last is not None and RANK[last.outcome] <= RANK[Outcome.ALERT]
        if granted:
            self._latched = False
            self._holding = False
            self._clear_steps = 0
        if self._sink is not None:
            self._sink({"type": "release", "t_ms": self._step_idx * self._dt_ms,
                        "authoriser": authoriser, "granted": granted})
        return granted

    # -- internals ------------------------------------------------------------------------
    def _extract(self, action: Any, t_ms: int) -> bool:
        try:
            values = self._extractor.extract(
                self.env, self._last_obs, action, t_ms, self._last_info
            )
        except Exception:  # fail closed: a broken extractor must never crash or free the robot
            for name in self._profile.signals:
                self._state.mark_unknown(name, t_ms)
            return True
        for name, value in values.items():
            self._state.update(name, value, t_ms)
        return False

    def _evaluate(self, t_ms: int, pending: CommandRequest | None) -> Any:
        if pending is None:
            scope: dict[str, Any] = {"pending": False}
        else:
            scope = {"pending": True, "kind": pending.kind, "source": pending.source}
            scope.update(dict(pending.payload))
        return self._engine.evaluate(self._state, t_ms, {"commands": scope})

    def _advance(self, obs: Any, info: dict[str, Any]) -> None:
        self._last_obs, self._last_info = obs, info
        self._step_idx += 1
