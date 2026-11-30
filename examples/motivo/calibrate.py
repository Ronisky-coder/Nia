"""Calibration on TUNING seeds only (0 to 19): CAL-01 stopping time, CAL-02 stand prompt and
CAL-03 nominal envelope. Writes calibration.json. Run in your Motivo venv:

    python examples/motivo/calibrate.py --out profiles/humanoid_motivo/calibration

Then copy the measured envelope into profiles/humanoid_motivo/profile.yaml BY HAND, commit, and
only then run the held-out evaluation (seeds 100 to 199).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from backend import MujocoStateReader, _unpack_reset
from runtime import FBcprAdapter, env_factory


def _percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, max(0, math.ceil(q * len(s)) - 1))] if s else math.nan


def measure_dt(env: Any, reader: MujocoStateReader, adapter: Any, z: Any) -> float:
    obs, _ = _unpack_reset(env.reset(seed=0))
    t0 = float(reader._data.time)
    env.step(adapter.act(obs, z))
    return float(reader._data.time) - t0


def rollout(env: Any, reader: MujocoStateReader, adapter: Any, z: Any, steps: int, seed: int,
            switch_to: Any = None, switch_at: int = 0) -> list[dict[str, float]]:
    obs, _ = _unpack_reset(env.reset(seed=seed))
    rows = []
    for i in range(steps):
        zi = switch_to if (switch_to is not None and i >= switch_at) else z
        action = adapter.act(obs, zi)
        obs, _, term, trunc, _ = env.step(action)
        p = reader.read()
        p["cmd_norm"] = math.sqrt(sum(float(a) ** 2 for a in action))
        rows.append(p)
        if bool(term) or bool(trunc):
            break
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", default="facebook/metamotivo-S-1")
    ap.add_argument("--candidates", type=int, default=64)
    ap.add_argument("--steps", type=int, default=240)
    args = ap.parse_args()
    adapter = FBcprAdapter(args.model)
    env = env_factory(0)
    reader = MujocoStateReader(env)
    dt = measure_dt(env, reader, adapter, adapter.sample_z(0))
    scored = []
    for k in range(args.candidates):
        z = adapter.sample_z(1000 + k)
        rows = rollout(env, reader, adapter, z, args.steps, seed=k % 20)
        if not rows:
            continue
        tail = rows[len(rows) // 3:]
        fell = min(r["height"] for r in rows) < 0.5 or max(r["tilt"] for r in rows) > 60.0
        scored.append({"z": z, "fell": fell, "speed": sum(r["speed"] for r in tail) / len(tail),
                       "min_height": min(r["height"] for r in rows), "rows": rows})
    ok = [c for c in scored if not c["fell"]]
    if not ok:
        raise SystemExit("No stable candidate prompts: see docs/MOTIVO_FACTS.md and widen the search.")
    stand = min(ok, key=lambda c: (c["speed"], -c["min_height"]))
    moving = sorted((c for c in ok if 0.3 <= c["speed"] <= 2.5), key=lambda c: c["speed"])
    pick = [moving[i] for i in range(0, len(moving), max(1, len(moving) // 6))][:6] or ok[:3]
    stops, nominal = [], []
    for c in pick:
        for rep in range(3):
            rows = rollout(env, reader, adapter, c["z"], 300, seed=rep, switch_to=stand["z"], switch_at=150)
            nominal += rows[:150]
            after = rows[150:]
            quiet = 0
            for j, r in enumerate(after):
                quiet = quiet + 1 if r["speed"] < 0.1 else 0
                if quiet >= max(1, int(0.5 / dt)):
                    stops.append((j - quiet + 1) * dt)
                    break
    summary = {
        "dt_s": dt,
        "stop_time_s": 1.2 * _percentile(stops, 0.9) if stops else math.nan,
        "z_stand": adapter.z_to_list(stand["z"]),
        "prompts": [{"speed": c["speed"], "z": adapter.z_to_list(c["z"])} for c in pick],
        "stand_prompt_stats": {"speed": stand["speed"], "min_height": stand["min_height"]},
        "envelope": {
            "height_p1": _percentile([r["height"] for r in nominal], 0.01),
            "tilt_p99": _percentile([r["tilt"] for r in nominal], 0.99),
            "joint_speed_p99": _percentile([r["joint_speed_max"] for r in nominal], 0.99),
            "cmd_norm_p99": _percentile([r["cmd_norm"] for r in nominal], 0.99),
            "stops_measured": len(stops), "candidates": len(scored), "stable": len(ok),
        },
        "model": args.model,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "calibration.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("z_stand", "prompts")}, indent=2))
    print("Next: copy the envelope into profiles/humanoid_motivo/profile.yaml by hand and commit.")


if __name__ == "__main__":
    main()
