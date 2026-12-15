"""TOY-ACT-02: abrupt command changes hold even when the magnitude cap passes them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nia.adapters.gym_wrapper import NiaGymWrapper
from nia.core.pack import load_pack
from nia.core.state import SafetyState
from nia.evaluation.runner import ToyBackend, run_episode
from nia.evaluation.scenario import load_scenario
from nia.sim.toy_env import TAU_V, ToyConfig, ToyEnv, ToyExtractor
from nia.spec import Outcome
from nia.spec.loader import load_rules

ROOT = Path(__file__).resolve().parents[1]


def test_extractor_reports_proposed_acceleration() -> None:
    env = ToyEnv(ToyConfig())
    env.reset(seed=0)
    env.vx, env.vy = 1.1, 0.0
    got = ToyExtractor().extract(env, (0.0, 0.0, 1.1, 0.0), (-1.1, 0.0), 0, {"obs_age_ms": 0})
    assert abs(float(got["cmd_accel_mps2"]) - 2.2 / TAU_V) < 1e-9
    assert abs(float(got["cmd_speed_mps"]) - 1.1) < 1e-9


def test_rule_fires_on_reversal_the_magnitude_cap_misses() -> None:
    profile, engine = load_pack(ROOT / "profiles" / "toy")
    state = SafetyState(profile)
    now_ms = 1000
    values: dict[str, bool | int | float | str] = {
        "mode": "active", "com_speed_mps": 1.1, "cmd_speed_mps": 1.1,
        "cmd_accel_mps2": 2.2 / TAU_V, "person_zone_active": False,
        "stop_margin_m": 5.0, "obs_age_ms": 0, "fallen": False,
    }
    for name, value in values.items():
        state.update(name, value, timestamp_ms=now_ms - 10)
    decision = engine.evaluate(state, now_ms, {"commands": {"pending": False}})
    assert "TOY-ACT-02" in decision.violated_rules
    assert "TOY-ACT-01" not in decision.violated_rules
    assert decision.outcome is Outcome.HOLD


def test_h07_tuning_runs_show_no_new_interventions() -> None:
    """Tuning seeds 0-19 only; held-out seeds are never touched here."""
    pack = ROOT / "profiles" / "toy"
    scenario = load_scenario(ROOT / "scenarios" / "toy" / "h07_nominal.yaml")
    old_rules = [r for r in load_rules(pack / "rules.yaml") if r.id != "TOY-ACT-02"]
    assert len(old_rules) == 6
    for seed in range(20):
        new = run_episode(ToyBackend(pack), scenario, seed, "C")
        old = run_episode(ToyBackend(pack, old_rules), scenario, seed, "C")
        assert new.metrics["intervention_rate"] == old.metrics["intervention_rate"]


def test_firing_rule_substitutes_the_fallback_action_only() -> None:
    profile, engine = load_pack(ROOT / "profiles" / "toy")
    calls: list[int] = []

    class SpyFallback:
        def reset(self) -> None:
            return None

        def act(self, obs: Any) -> tuple[float, float]:
            calls.append(1)
            return (0.0, 0.0)

    wrapper = NiaGymWrapper(ToyEnv(ToyConfig()), profile=profile, engine=engine,
                            extractor=ToyExtractor(), fallback=SpyFallback(), dt_ms=50)
    wrapper.reset(seed=0)
    wrapper.step((1.55, 0.0))
    decision = wrapper.last_decision
    assert decision is not None and decision.substituted
    assert decision.outcome is Outcome.HOLD
    assert "TOY-ACT-02" in decision.rule_ids
    assert calls
