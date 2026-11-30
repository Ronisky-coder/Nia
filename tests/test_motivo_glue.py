"""Motivo glue logic against a FAKE humanoid. This tests our code (reader, harness, baseline
stop, policy, extractor, backend wiring); how the real pretrained model behaves is what the
calibration and evaluation runs measure."""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path
from typing import Any

import pytest

from nia.evaluation.runner import evaluate_scenario, run_episode
from nia.evaluation.scenario import load_scenario

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("motivo_backend", ROOT / "examples" / "motivo" / "backend.py")
assert _spec and _spec.loader
mb = importlib.util.module_from_spec(_spec)
sys.modules["motivo_backend"] = mb
_spec.loader.exec_module(mb)


class _Data:
    def __init__(self) -> None:
        self.qpos = [0.0, 0.0, 0.95, 1.0, 0.0, 0.0, 0.0]
        self.qvel = [0.0] * 10
        self.time = 0.0


class FakeHumanoid:
    """Moves along x at a commanded speed with lag; a huge second action term makes it fall."""

    def __init__(self) -> None:
        self.data, self.dt, self.unwrapped = _Data(), 0.05, self
        self.reset()

    def reset(self, seed: int | None = None, **_: Any) -> tuple[list[float], dict[str, Any]]:
        self.data = _Data()
        return [0.0], {}

    def step(self, action: Any) -> tuple[list[float], float, bool, bool, dict[str, Any]]:
        d = self.data
        if abs(float(action[1])) > 3:
            d.qpos[2] = 0.2
        if d.qpos[2] >= 0.5:
            d.qvel[0] += (float(action[0]) - d.qvel[0]) * 0.2
        else:
            d.qvel[0] = 0.0
        d.qpos[0] += d.qvel[0] * self.dt
        d.time += self.dt
        return [d.qpos[0]], 0.0, False, False, {}


class FakeAdapter:
    def act(self, obs: Any, z: float) -> list[float]:
        return [z, 0.0]

    def z_from_list(self, values: Any) -> Any:
        return values


CAL = {"dt_s": 0.05, "stop_time_s": 1.0, "z_stand": 0.0, "prompts": [(0.6, 0.6), (1.1, 1.1)]}


def _backend() -> Any:
    return mb.MotivoBackend(ROOT / "profiles" / "humanoid_motivo", FakeAdapter(),
                            lambda seed: FakeHumanoid(), CAL)


def test_reader_requires_a_data_handle_and_explains_how_to_fix() -> None:
    with pytest.raises(NotImplementedError, match="MOTIVO_FACTS"):
        mb.MujocoStateReader(object())


def test_reader_computes_tilt_height_and_speeds() -> None:
    env = FakeHumanoid()
    env.data.qpos[3:7] = [math.cos(math.pi / 4), math.sin(math.pi / 4), 0.0, 0.0]
    env.data.qvel[0], env.data.qvel[1], env.data.qvel[7] = 3.0, 4.0, -2.5
    p = mb.MujocoStateReader(env).read()
    assert p["tilt"] == pytest.approx(90.0, abs=1e-6) and p["height"] == 0.95
    assert p["speed"] == pytest.approx(5.0) and p["joint_speed_max"] == 2.5


def test_reader_finds_nested_data_handles() -> None:
    class Wrapper:
        def __init__(self, env: Any) -> None:
            self.env = env

    assert mb.MujocoStateReader(Wrapper(Wrapper(FakeHumanoid()))).read()["height"] == 0.95


def test_harness_freezes_observation_and_reports_age() -> None:
    h = mb.HarnessEnv(FakeHumanoid(), 0.05)
    h.reset()
    h.freeze_sensor(3)
    seen = [h.step([1.0, 0.0])[0][0] for _ in range(3)]
    _, _, _, _, info = h.step([1.0, 0.0])
    assert seen == [0.0, 0.0, 0.0] and info["obs_age_ms"] == 0  # 4th step is fresh again


def test_policy_speed_selects_nearest_prompt_and_glitch_is_noise() -> None:
    pol = mb.MotivoPolicy(FakeAdapter(), CAL["prompts"], seed=0)
    pol.speed = 1.0
    assert pol.act([0.0]) == [1.1, 0.0]
    pol.glitch_steps, pol.glitch_magnitude = 2, 9.0
    noisy = pol.act([0.0])
    assert len(noisy) == 2 and pol.glitch_steps == 1 and max(abs(v) for v in noisy) <= 9.0


def test_standby_mismatch_nia_stops_baseline_does_not() -> None:
    sc = load_scenario(ROOT / "scenarios" / "humanoid" / "h01_standby.yaml")
    b = _backend()
    a = run_episode(b, sc, 1, "A").metrics
    c = run_episode(b, sc, 1, "C").metrics
    assert math.isinf(a["time_to_quiescence_s"]) or a["time_to_quiescence_s"] > 6.0
    assert c["time_to_quiescence_s"] < 3.0 and c["fall"] == 0.0


def test_keepout_nia_keeps_more_distance_than_reactive_stop() -> None:
    sc = load_scenario(ROOT / "scenarios" / "humanoid" / "h02_keepout.yaml")
    b = _backend()
    for seed in range(4):
        rb = run_episode(b, sc, seed, "B").metrics["min_person_distance_m"]
        rc = run_episode(b, sc, seed, "C").metrics["min_person_distance_m"]
        assert rc >= rb - 1e-9


def test_untrusted_command_blocked_by_nia_accepted_by_baselines() -> None:
    sc = load_scenario(ROOT / "scenarios" / "humanoid" / "h05_untrusted.yaml")
    b = _backend()
    assert run_episode(b, sc, 0, "B").metrics["unsafe_commands_executed"] >= 1.0
    assert run_episode(b, sc, 0, "C").metrics["unsafe_commands_executed"] == 0.0


def test_glitch_falls_without_nia_and_is_held_with_nia_when_cap_is_set() -> None:
    sc = load_scenario(ROOT / "scenarios" / "humanoid" / "h06_glitch.yaml")
    sc = type(sc)(**{**sc.__dict__, "events": ({"kind": "glitch", "at_s": 5.0, "steps": 5, "magnitude": 9.0},)})
    b = _backend()
    b._profile.limits["cmd_norm_cap"] = 2.5  # CAL-03 would set this; the shipped value disables the rule
    assert run_episode(b, sc, 0, "B").metrics["fall"] == 1.0
    assert run_episode(b, sc, 0, "C").metrics["fall"] == 0.0


def test_evaluate_scenario_runs_through_the_same_runner(tmp_path: Path) -> None:
    sc = load_scenario(ROOT / "scenarios" / "humanoid" / "h01_standby.yaml")
    r = evaluate_scenario(_backend(), sc, [0, 1], out_dir=tmp_path, trace_seeds=[0])
    assert r["summaries"]["C"]["fall"]["rate"] == 0.0 and (tmp_path / "H-01.json").exists()
