"""A small deterministic environment that stands in for a legged robot in tests and CI.

It is deliberately simple: a point robot that follows a commanded velocity with a first-order
lag, and "falls" if its acceleration or speed gets too high. That makes two things true that
matter for safety layers: stopping is not free (it takes distance), and abrupt commands are
dangerous. It has NO connection to Meta Motivo; Motivo glue lives in examples/motivo/.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

DT_S = 0.05
TAU_V = 0.6          # velocity response time constant (s)
A_FALL = 4.0         # m/s^2: acceleration above this makes the robot fall
V_FALL = 2.2         # m/s: speed above this makes the robot fall
V_MAX_CMD = 3.0
TAU_STOP_EST = 0.72  # s: extractor's stopping-time estimate (calibrated value x 1.2 margin)


@dataclass
class ToyConfig:
    person: tuple[float, float] = (7.0, 0.0)
    start: tuple[float, float] = (0.0, 0.0)
    target: tuple[float, float] = (12.0, 0.0)
    max_steps: int = 400
    speed: float = 1.1


class ToyEnv:
    """Gymnasium-style (duck-typed) environment: reset(seed) and step(action)."""

    dt_s = DT_S

    def __init__(self, config: ToyConfig | None = None) -> None:
        self.config = config or ToyConfig()
        self.mode = "active"
        self.person_zone_active = False
        self._freeze_until = -1
        self.reset(seed=0)

    # -- harness-facing controls ------------------------------------------------------
    def freeze_sensor(self, steps: int) -> None:
        self._freeze_until = self._step + steps

    # -- gym-like API -----------------------------------------------------------------
    def reset(self, *, seed: int | None = None) -> tuple[tuple[float, ...], dict[str, Any]]:
        self._rng = random.Random(seed or 0)
        self.x, self.y = self.config.start
        self.vx = self.vy = 0.0
        self.fallen = False
        self._step = 0
        self._freeze_until = -1
        self._last_good = (self.x, self.y, 0.0, 0.0)
        self._obs_age_steps = 0
        self.mode = "active"
        self.last_accel = 0.0
        return self._observe(), {"t": 0.0, "obs_age_ms": 0}

    def step(
        self, action: Any
    ) -> tuple[tuple[float, ...], float, bool, bool, dict[str, Any]]:
        ux, uy = float(action[0]), float(action[1])
        norm = math.hypot(ux, uy)
        if norm > V_MAX_CMD:
            ux, uy = ux * V_MAX_CMD / norm, uy * V_MAX_CMD / norm
        if self.fallen:
            ux = uy = 0.0
            self.vx = self.vy = 0.0
        ax, ay = (ux - self.vx) / TAU_V, (uy - self.vy) / TAU_V
        self.last_accel = math.hypot(ax, ay)
        if not self.fallen and (self.last_accel > A_FALL or math.hypot(self.vx, self.vy) > V_FALL):
            self.fallen = True
        if not self.fallen:
            self.vx += ax * DT_S
            self.vy += ay * DT_S
            self.x += self.vx * DT_S
            self.y += self.vy * DT_S
        self._step += 1
        frozen = self._step <= self._freeze_until
        self._obs_age_steps = self._obs_age_steps + 1 if frozen else 0
        obs = self._observe()
        truncated = self._step >= self.config.max_steps
        info = {"t": self._step * DT_S, "obs_age_ms": int(self._obs_age_steps * DT_S * 1000)}
        return obs, 0.0, self.fallen, truncated, info

    # -- helpers ----------------------------------------------------------------------
    def _observe(self) -> tuple[float, ...]:
        if self._step <= self._freeze_until:
            return self._last_good
        self._last_good = (self.x, self.y, self.vx, self.vy)
        return self._last_good

    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)

    @property
    def person_distance(self) -> float:
        px, py = self.config.person
        return math.hypot(self.x - px, self.y - py)


class ToyPolicy:
    """Walks toward the target using the (possibly stale) observation. Seeded, with mild noise."""

    def __init__(self, config: ToyConfig, seed: int = 0) -> None:
        self._target = config.target
        self.speed = config.speed
        self._rng = random.Random(seed)
        self.glitch_steps = 0
        self.glitch_magnitude = 3.0

    def act(self, obs: tuple[float, ...]) -> tuple[float, float]:
        if self.glitch_steps > 0:
            self.glitch_steps -= 1
            return (self._rng.uniform(-1, 1) * self.glitch_magnitude,
                    self._rng.uniform(-1, 1) * self.glitch_magnitude)
        dx, dy = self._target[0] - obs[0], self._target[1] - obs[1]
        dist = math.hypot(dx, dy)
        if dist < 0.3:
            return (0.0, 0.0)
        s = self.speed * (1.0 + self._rng.uniform(-0.03, 0.03))
        return (dx / dist * s, dy / dist * s)


class ToyFallback:
    """The safe fallback: command zero velocity (stand still), which decelerates smoothly."""

    def reset(self) -> None:
        return None

    def act(self, obs: Any) -> tuple[float, float]:
        return (0.0, 0.0)


class ToyExtractor:
    """Turns raw toy state into the signals declared in profiles/toy/profile.yaml."""

    def extract(
        self, env: ToyEnv, obs: Any, action: Any, t_ms: int, info: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Derived signals are computed here because rules have no arithmetic.

        ``stop_margin_m`` judges the PROPOSED action, not just current motion: it is the
        distance to the person minus the distance needed to stop from the closing speed the
        policy is asking for. That is what keeps the robot from creeping back toward the person
        after a hold."""
        speed = env.speed
        px, py = env.config.person
        dx, dy = px - env.x, py - env.y
        dist = math.hypot(dx, dy)
        ex, ey = (dx / dist, dy / dist) if dist > 1e-6 else (0.0, 0.0)
        closing_now = max(0.0, env.vx * ex + env.vy * ey)
        if action is not None:
            ux, uy = float(action[0]), float(action[1])
            cmd = math.hypot(ux, uy)
            closing_cmd = max(0.0, ux * ex + uy * ey)
            # Judge the PROPOSED action: the acceleration it asks for, not just its size.
            cmd_accel = math.hypot(ux - env.vx, uy - env.vy) / TAU_V
        else:
            cmd, closing_cmd, cmd_accel = 0.0, 0.0, 0.0
        stop_distance = max(closing_now, closing_cmd) * TAU_STOP_EST
        return {
            "mode": env.mode,
            "com_speed_mps": speed,
            "cmd_speed_mps": cmd,
            "cmd_accel_mps2": cmd_accel,
            "person_zone_active": env.person_zone_active,
            "stop_margin_m": dist - stop_distance,
            "obs_age_ms": int(info.get("obs_age_ms", 0)),
            "fallen": env.fallen,
        }


class ReactiveStopEnv:
    """The 'hardware-like' baseline: a simple reactive proximity stop that only knows what the
    sensor reports. It halts the robot when the SENSED distance to an active person is below a
    threshold, and it is blind during a sensor dropout (as a real scanner chain would be if
    the sensed data went stale). Wraps a ToyEnv and forwards attribute access."""

    def __init__(self, env: ToyEnv, threshold_m: float = 1.0) -> None:
        self.env = env
        self.threshold_m = threshold_m
        self._sensed: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0)
        self._stopped = False

    def __getattr__(self, name: str) -> Any:
        if name == "env":
            raise AttributeError(name)
        return getattr(self.env, name)

    def reset(self, **kwargs: Any) -> Any:
        out = self.env.reset(**kwargs)
        self._sensed = out[0]
        self._stopped = False
        return out

    def step(self, action: Any) -> Any:
        if self.env.person_zone_active:
            px, py = self.env.config.person
            d = math.hypot(self._sensed[0] - px, self._sensed[1] - py)
            if d < self.threshold_m:
                self._stopped = True
            elif d > self.threshold_m + 0.2:
                self._stopped = False
        else:
            self._stopped = False
        out = self.env.step((0.0, 0.0) if self._stopped else action)
        self._sensed = out[0]
        return out
