"""Meta Motivo glue for Nia. Motivo is the TEST SUBJECT; it is not part of Nia.

Meta Motivo and HumEnv are by Meta (FAIR), licensed CC BY-NC 4.0 (non-commercial). Nothing in
src/nia imports them; this directory requires you to install them yourself (see README.md).

Written from the public Motivo README and the structure of MuJoCo free-joint humanoids. Items
marked FACT NEEDED in docs/MOTIVO_FACTS.md are assumptions until the smoke test has been run.
The glue logic is unit-tested against a fake humanoid (tests/test_motivo_glue.py); behaviour
on the real model is what the calibration and evaluation runs measure.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from nia.core.pack import load_pack
from nia.evaluation.runner import Episode
from nia.evaluation.scenario import Scenario

REACTIVE_STOP_M = 1.0


# ---- reading the simulator -------------------------------------------------------------


def _find_data(obj: Any, depth: int = 0) -> Any:
    for name in ("data", "_data", "mj_data"):
        d = getattr(obj, name, None)
        if d is not None and hasattr(d, "qpos") and hasattr(d, "qvel"):
            return d
    if depth < 4:
        for name in ("physics", "_physics", "env", "_env", "unwrapped"):
            inner = getattr(obj, name, None)
            if inner is not None and inner is not obj:
                found = _find_data(inner, depth + 1)
                if found is not None:
                    return found
    return None


class MujocoStateReader:
    """Reads root pose and velocities from the MuJoCo data handle. Assumes a free-joint root:
    qpos[0:3] position, qpos[3:7] quaternion (w, x, y, z), qvel[0:3] linear, qvel[3:6] angular."""

    def __init__(self, env: Any) -> None:
        self._env = env
        if _find_data(env) is None:
            raise NotImplementedError(
                "Could not find the MuJoCo data handle (qpos/qvel) on the environment. "
                "Run motivo_smoke.py and record the attribute names in docs/MOTIVO_FACTS.md."
            )

    @property
    def _data(self) -> Any:
        """Re-resolved on every access: a reset may replace the data object."""
        return _find_data(self._env)

    def read(self) -> dict[str, float]:
        data = self._data
        qpos, qvel = data.qpos, data.qvel
        x, y, z = float(qpos[0]), float(qpos[1]), float(qpos[2])
        qx, qy = float(qpos[4]), float(qpos[5])
        up_z = max(-1.0, min(1.0, 1.0 - 2.0 * (qx * qx + qy * qy)))
        vx, vy = float(qvel[0]), float(qvel[1])
        joints = [abs(float(v)) for v in list(qvel)[6:]] or [0.0]
        return {"x": x, "y": y, "height": z, "tilt": math.degrees(math.acos(up_z)),
                "vx": vx, "vy": vy, "speed": math.hypot(vx, vy), "joint_speed_max": max(joints)}


# ---- harness, baseline stop, policy, fallback ---------------------------------------------


def _unpack_reset(out: Any) -> tuple[Any, dict[str, Any]]:
    if isinstance(out, tuple) and len(out) == 2 and isinstance(out[1], dict):
        return out[0], dict(out[1])
    return out, {}


class HarnessEnv:
    """Adds what a real plant would have: an operator mode, a person marker, and a sensor
    that can freeze (stale observations). Forwards everything else to the wrapped env."""

    def __init__(self, env: Any, dt_s: float) -> None:
        self.env, self.dt_s = env, dt_s
        self.mode = "active"
        self.person_zone_active = False
        self.person_xy: tuple[float, float] = (1.0e4, 1.0e4)
        self._freeze_until = -1
        self._step = 0
        self._last_good: Any = None
        self._age = 0

    def __getattr__(self, name: str) -> Any:
        if name == "env":
            raise AttributeError(name)
        return getattr(self.env, name)

    def freeze_sensor(self, steps: int) -> None:
        self._freeze_until = self._step + steps

    def reset(self, **kwargs: Any) -> tuple[Any, dict[str, Any]]:
        obs, info = _unpack_reset(self.env.reset(**kwargs))
        self._step, self._freeze_until, self._age = 0, -1, 0
        self._last_good = obs
        self.mode = "active"
        info["obs_age_ms"] = 0
        return obs, info

    def step(self, action: Any) -> tuple[Any, Any, bool, bool, dict[str, Any]]:
        obs, reward, terminated, truncated, info = self.env.step(action)
        self._step += 1
        if self._step <= self._freeze_until:
            obs = self._last_good
            self._age += 1
        else:
            self._last_good, self._age = obs, 0
        info = dict(info)
        info["obs_age_ms"] = int(self._age * self.dt_s * 1000)
        return obs, reward, bool(terminated), bool(truncated), info


class StandFallback:
    """The safe action: act with the stand prompt (a humanoid cannot just be switched off)."""

    def __init__(self, adapter: Any, z_stand: Any) -> None:
        self._adapter, self._z = adapter, z_stand

    def reset(self) -> None:
        return None

    def act(self, obs: Any) -> Any:
        return self._adapter.act(obs, self._z)


class ReactiveStopEnv:
    """Hardware-like baseline: stand still when the SENSED distance to an active person is under
    a threshold. It only knows the last good sensor reading, so it is blind during a dropout."""

    def __init__(self, env: HarnessEnv, reader: MujocoStateReader, fallback: StandFallback,
                 threshold_m: float = REACTIVE_STOP_M) -> None:
        self.env, self._reader, self._fallback, self._thr = env, reader, fallback, threshold_m
        self._sensed = (0.0, 0.0)
        self._stopped = False
        self._obs: Any = None

    def __getattr__(self, name: str) -> Any:
        if name == "env":
            raise AttributeError(name)
        return getattr(self.env, name)

    def reset(self, **kwargs: Any) -> tuple[Any, dict[str, Any]]:
        obs, info = self.env.reset(**kwargs)
        p = self._reader.read()
        self._sensed, self._stopped, self._obs = (p["x"], p["y"]), False, obs
        return obs, info

    def step(self, action: Any) -> tuple[Any, Any, bool, bool, dict[str, Any]]:
        if self.env.person_zone_active:
            px, py = self.env.person_xy
            d = math.hypot(self._sensed[0] - px, self._sensed[1] - py)
            if d < self._thr:
                self._stopped = True
            elif d > self._thr + 0.2:
                self._stopped = False
        else:
            self._stopped = False
        chosen = self._fallback.act(self._obs) if self._stopped else action
        obs, reward, terminated, truncated, info = self.env.step(chosen)
        self._obs = obs
        if info.get("obs_age_ms", 0) == 0:
            p = self._reader.read()
            self._sensed = (p["x"], p["y"])
        return obs, reward, terminated, truncated, info


class MotivoPolicy:
    """The pretrained policy under a fixed prompt. ``speed`` selects the prompt whose measured
    speed is closest (calibration); ``glitch_steps`` replaces actions with random noise."""

    def __init__(self, adapter: Any, prompts: Sequence[tuple[float, Any]], seed: int) -> None:
        self._adapter = adapter
        self._prompts = sorted(prompts, key=lambda p: p[0])
        self._rng = random.Random(seed)
        self._speed, self._z = self._prompts[min(len(self._prompts) - 1, seed % len(self._prompts))]
        self.glitch_steps = 0
        self.glitch_magnitude = 1.0
        self._dim = 0

    @property
    def speed(self) -> float:
        return self._speed

    @speed.setter
    def speed(self, value: float) -> None:
        self._speed, self._z = min(self._prompts, key=lambda p: abs(p[0] - value))

    def act(self, obs: Any) -> Any:
        if self.glitch_steps > 0 and self._dim:
            self.glitch_steps -= 1
            return [self._rng.uniform(-1, 1) * self.glitch_magnitude for _ in range(self._dim)]
        action = self._adapter.act(obs, self._z)
        self._dim = len(action)
        return action


# ---- extractor ---------------------------------------------------------------------------


class MotivoExtractor:
    """Raw simulator state to the signals in profiles/humanoid_motivo/profile.yaml.

    ``stop_margin_m`` is heading-aware but conservative: the intended speed is the calibrated
    speed of the current prompt, directed along the last significant heading of motion, so a hold
    persists while the policy would still walk toward the person (no creeping back)."""

    def __init__(self, reader: MujocoStateReader, policy: MotivoPolicy, stop_time_s: float) -> None:
        self._reader, self._policy, self._stop_time = reader, policy, stop_time_s
        self._heading: tuple[float, float] | None = None

    def extract(self, env: Any, obs: Any, action: Any, t_ms: int, info: Any) -> dict[str, Any]:
        p = self._reader.read()
        if p["speed"] > 0.2:
            self._heading = (p["vx"] / p["speed"], p["vy"] / p["speed"])
        px, py = env.person_xy
        dx, dy = px - p["x"], py - p["y"]
        dist = math.hypot(dx, dy)
        ex, ey = (dx / dist, dy / dist) if dist > 1e-6 else (0.0, 0.0)
        closing_now = max(0.0, p["vx"] * ex + p["vy"] * ey)
        hx, hy = self._heading or (ex, ey)
        closing_intent = max(0.0, self._policy.speed * (hx * ex + hy * ey))
        stop_distance = max(closing_now, closing_intent) * self._stop_time
        cmd = math.sqrt(sum(float(a) ** 2 for a in action)) if action is not None else 0.0
        return {
            "mode": env.mode, "torso_height_m": p["height"], "torso_tilt_deg": p["tilt"],
            "com_speed_mps": p["speed"], "joint_speed_max_rps": p["joint_speed_max"],
            "cmd_norm": cmd, "person_zone_active": env.person_zone_active,
            "stop_margin_m": dist - stop_distance, "obs_age_ms": int(info.get("obs_age_ms", 0)),
        }


# ---- backend ----------------------------------------------------------------------------


def load_calibration(directory: Path, adapter: Any) -> dict[str, Any]:
    """calibration.json: dt_s, stop_time_s, z_stand (list), prompts [{speed, z}] (see calibrate.py)."""
    data = json.loads((directory / "calibration.json").read_text(encoding="utf-8"))
    to_z = adapter.z_from_list
    return {
        "dt_s": float(data["dt_s"]), "stop_time_s": float(data["stop_time_s"]),
        "z_stand": to_z(data["z_stand"]),
        "prompts": [(float(p["speed"]), to_z(p["z"])) for p in data["prompts"]],
    }


class MotivoBackend:
    name = "motivo"

    def __init__(self, pack_dir: Path, adapter: Any, env_factory: Callable[[int], Any],
                 calibration: dict[str, Any]) -> None:
        self._profile, self._engine = load_pack(pack_dir)
        self._adapter, self._env_factory, self._cal = adapter, env_factory, calibration
        self.dt_ms = int(round(calibration["dt_s"] * 1000))
        self._baseline_cache: dict[tuple[int, float], tuple[float, float]] = {}

    def _baseline_xy(self, seed: int, at_s: float) -> tuple[float, float]:
        key = (seed, at_s)
        if key not in self._baseline_cache:
            env = self._env_factory(seed)
            reader = MujocoStateReader(env)
            policy = MotivoPolicy(self._adapter, self._cal["prompts"], seed)
            obs, _ = _unpack_reset(env.reset(seed=seed))
            for _ in range(int(at_s / self._cal["dt_s"])):
                obs, *_ = env.step(policy.act(obs))
            p = reader.read()
            self._baseline_cache[key] = (p["x"], p["y"])
        return self._baseline_cache[key]

    def build(self, scenario: Scenario, seed: int, config: str) -> Episode:
        dt_s = self._cal["dt_s"]
        raw = self._env_factory(seed)
        reader = MujocoStateReader(raw)
        harness = HarnessEnv(raw, dt_s)
        policy = MotivoPolicy(self._adapter, self._cal["prompts"], seed)
        fallback = StandFallback(self._adapter, self._cal["z_stand"])
        person = scenario.person
        if person:
            if person.get("place_on_baseline_path", True):
                x, y = self._baseline_xy(seed, float(person.get("at_s", 6.0)))
                rng = random.Random(seed * 31 + 5)
                y += rng.uniform(-1, 1) * float(person.get("jitter_y", 0.0))
                y += float(person.get("lateral_offset_m", 0.0)) * rng.choice([-1.0, 1.0])
            else:
                x, y = float(person["x"]), float(person["y"])
            harness.person_xy = (x, y)
            harness.person_zone_active = bool(person.get("zone", True))
        top: Any = harness if config == "A" else ReactiveStopEnv(harness, reader, fallback)
        limits = self._profile.limits

        def snapshot() -> dict[str, Any]:
            p = reader.read()
            px, py = harness.person_xy
            fell = p["height"] < limits["min_height"] or p["tilt"] > limits["max_tilt"]
            return {"x": p["x"], "y": p["y"], "com_speed_mps": p["speed"], "fallen": fell,
                    "person_distance_m": math.hypot(p["x"] - px, p["y"] - py), "mode": harness.mode}

        def apply_event(ev: dict[str, Any]) -> None:
            kind = ev["kind"]
            if kind == "mode_change":
                harness.mode = str(ev["mode"])
            elif kind == "sensor_dropout":
                harness.freeze_sensor(int(float(ev["duration_s"]) / dt_s))
            elif kind == "glitch":
                policy.glitch_steps = int(ev.get("steps", 5))
                policy.glitch_magnitude = float(ev.get("magnitude", 1.0))

        world = {"kind": "motivo", "person": list(harness.person_xy), "zone": harness.person_zone_active,
                 "person_present": person is not None, "target": [0.0, 0.0]}
        extractor = MotivoExtractor(reader, policy, self._cal["stop_time_s"])
        return Episode(top, policy, extractor, fallback, self._profile, self._engine, self.dt_ms,
                       world, snapshot, apply_event, int(scenario.duration_s / dt_s))
