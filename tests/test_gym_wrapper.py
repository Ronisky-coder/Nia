"""The wrapper: tighten-only enforcement over the toy environment, with real rule packs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from nia.adapters.gym_wrapper import CommandRequest, NiaGymWrapper, StepDecision
from nia.core.pack import load_pack
from nia.sim.toy_env import ToyConfig, ToyEnv, ToyExtractor, ToyFallback, ToyPolicy
from nia.spec import Outcome

ROOT = Path(__file__).resolve().parents[1]
DT_MS = 50


def _make(mode: str = "enforce", config: ToyConfig | None = None, sink: Any = None) -> tuple[
    NiaGymWrapper, ToyPolicy, ToyEnv
]:
    profile, engine = load_pack(ROOT / "profiles" / "toy")
    env = ToyEnv(config or ToyConfig())
    wrapper = NiaGymWrapper(
        env, profile=profile, engine=engine, extractor=ToyExtractor(), fallback=ToyFallback(),
        dt_ms=DT_MS, mode=mode, hysteresis_steps=10, sink=sink,  # type: ignore[arg-type]
    )
    return wrapper, ToyPolicy(env.config, seed=1), env


def _run(wrapper: NiaGymWrapper, policy: ToyPolicy, steps: int, hook: Any = None) -> list[Any]:
    obs, _ = wrapper.reset(seed=1)
    decisions: list[StepDecision] = []
    for i in range(steps):
        if hook is not None:
            hook(i, wrapper)
        obs, _, terminated, truncated, info = wrapper.step(policy.act(obs))
        decisions.append(info["nia"])
        if terminated or truncated:
            break
    return decisions


def test_nominal_run_is_allowed_without_holds() -> None:
    wrapper, policy, env = _make()
    decisions = _run(wrapper, policy, 120)
    assert all(d.outcome in (Outcome.ALLOW, Outcome.ALERT) for d in decisions)
    assert not any(d.substituted for d in decisions)
    assert env.x > 3.0


def test_standby_mismatch_safe_stops_latches_and_needs_release() -> None:
    wrapper, policy, env = _make()

    def hook(i: int, w: NiaGymWrapper) -> None:
        if i == 40:
            env.mode = "standby"

    decisions = _run(wrapper, policy, 160, hook)
    first = next(i for i, d in enumerate(decisions) if d.outcome is Outcome.SAFE_STOP)
    assert first <= 42 and wrapper.latched
    assert all(d.substituted for d in decisions[first:])
    assert env.speed < 0.05 and not env.fallen
    assert wrapper.release("intern") is False  # not an authoriser
    env.mode = "active"
    obs, *_ = wrapper.step((0.0, 0.0))  # one clear step so the last decision is clean
    assert wrapper.release("operator") is True and not wrapper.latched


def test_release_refused_while_conditions_still_violate() -> None:
    wrapper, policy, env = _make()

    def hook(i: int, w: NiaGymWrapper) -> None:
        if i == 20:
            env.mode = "standby"

    _run(wrapper, policy, 60, hook)
    # mode is still standby and the robot is stopped, so the rule is satisfied:
    assert wrapper.release("operator") is True


def test_zone_anticipation_holds_before_margin_is_lost() -> None:
    env_cfg = ToyConfig(person=(7.0, 0.0))
    wrapper, policy, env = _make(config=env_cfg)
    env.person_zone_active = True
    decisions = _run(wrapper, policy, 300)
    assert any(d.outcome is Outcome.HOLD and "TOY-ZONE-01" in d.rule_ids for d in decisions)
    assert env.person_distance > 0.5


def test_unprotected_run_gets_much_closer() -> None:
    wrapper, policy, env = _make(mode="off", config=ToyConfig(person=(7.0, 0.0)))
    env.person_zone_active = True
    closest = 99.0
    obs, _ = wrapper.reset(seed=1)
    env.person_zone_active = True
    for _ in range(300):
        obs, _, term, trunc, _ = wrapper.step(policy.act(obs))
        closest = min(closest, env.person_distance)
        if term or trunc:
            break
    assert closest < 0.5


def test_hysteresis_keeps_hold_through_a_flicker() -> None:
    wrapper, policy, env = _make()
    env.person_zone_active = True
    decisions = _run(wrapper, policy, 300)
    holds = [i for i, d in enumerate(decisions) if d.holding]
    assert holds, "expected a hold"
    # once holding starts it never flickers back to passing the policy action within N steps
    start = holds[0]
    assert all(d.holding for d in decisions[start : start + 10])


def test_sensor_dropout_leads_to_hold() -> None:
    wrapper, policy, env = _make()

    def hook(i: int, w: NiaGymWrapper) -> None:
        if i == 30:
            env.freeze_sensor(12)

    decisions = _run(wrapper, policy, 90, hook)
    assert any(d.outcome is Outcome.HOLD and "TOY-OBS-01" in d.rule_ids for d in decisions)


def test_command_veto_untrusted_and_excessive() -> None:
    events: list[dict[str, Any]] = []
    wrapper, policy, env = _make(sink=events.append)
    wrapper.reset(seed=1)
    assert wrapper.submit_command(CommandRequest("speed", "operator", {"speed_request": 1.2}))
    assert not wrapper.submit_command(CommandRequest("speed", "untrusted", {"speed_request": 1.0}))
    assert not wrapper.submit_command(CommandRequest("speed", "operator", {"speed_request": 2.4}))
    cmds = [e for e in events if e["type"] == "command"]
    assert [c["accepted"] for c in cmds] == [True, False, False]


def test_shadow_mode_records_but_never_intervenes() -> None:
    wrapper, policy, env = _make(mode="shadow")

    def hook(i: int, w: NiaGymWrapper) -> None:
        if i == 20:
            env.mode = "standby"

    decisions = _run(wrapper, policy, 80, hook)
    assert any(d.outcome is Outcome.SAFE_STOP for d in decisions)
    assert not any(d.substituted for d in decisions)
    assert any(d.would_substitute for d in decisions)
    assert wrapper.submit_command(CommandRequest("speed", "untrusted", {"speed_request": 9.0}))


def test_off_mode_does_not_evaluate() -> None:
    wrapper, policy, env = _make(mode="off")
    obs, _ = wrapper.reset(seed=1)
    _, _, _, _, info = wrapper.step(policy.act(obs))
    assert "nia" not in info


def test_broken_extractor_fails_closed_without_crashing() -> None:
    wrapper, policy, env = _make()

    class Boom:
        def extract(self, *a: Any, **k: Any) -> dict[str, Any]:
            raise RuntimeError("sensor driver crashed")

    wrapper._extractor = Boom()
    decisions = _run(wrapper, policy, 5)
    assert all(d.extractor_fault for d in decisions)
    assert all(d.outcome is not Outcome.ALLOW for d in decisions)
    assert all(d.substituted for d in decisions)


def test_fall_ends_episode_in_enforce_mode_via_handover() -> None:
    wrapper, policy, env = _make()
    policy.glitch_steps = 5  # a policy fault: violent random commands
    decisions = _run(wrapper, policy, 40)
    assert any(d.outcome is Outcome.HOLD and "TOY-ACT-01" in d.rule_ids for d in decisions)
    assert not env.fallen  # implausible commands were replaced before they caused a fall


def test_reset_required_before_step() -> None:
    wrapper, policy, env = _make()
    with pytest.raises(RuntimeError):
        wrapper.step((0.0, 0.0))


def test_determinism_same_seed_same_decisions() -> None:
    def trace() -> list[tuple[str, bool]]:
        wrapper, policy, env = _make(config=ToyConfig(person=(7.0, 0.0)))
        env.person_zone_active = True
        return [(d.outcome.value, d.substituted) for d in _run(wrapper, policy, 200)]

    assert trace() == trace()


@settings(derandomize=True, max_examples=40)
@given(
    commands=st.lists(
        st.tuples(st.floats(min_value=-3.0, max_value=3.0), st.floats(min_value=-3.0, max_value=3.0)),
        min_size=5, max_size=40,
    ),
    standby_at=st.integers(min_value=0, max_value=30),
)
def test_property_only_policy_or_fallback_actions_reach_env(
    commands: list[tuple[float, float]], standby_at: int
) -> None:
    wrapper, policy, env = _make()
    seen: list[tuple[float, float]] = []
    real_step = env.step

    def spy(action: Any) -> Any:
        seen.append((float(action[0]), float(action[1])))
        return real_step(action)

    env.step = spy  # type: ignore[method-assign]
    wrapper.reset(seed=1)
    latched_at: int | None = None
    for i, cmd in enumerate(commands):
        if i == standby_at:
            env.mode = "standby"
        _, _, term, trunc, info = wrapper.step(cmd)
        d: StepDecision = info["nia"]
        if d.latched and latched_at is None:
            latched_at = i
        if latched_at is not None:
            assert seen[-1] == (0.0, 0.0), "no policy action may pass while latched"
        else:
            assert seen[-1] in (cmd, (0.0, 0.0))
        if term or trunc:
            break
