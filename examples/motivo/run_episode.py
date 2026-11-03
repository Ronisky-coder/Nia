"""Run one scenario episode, or a whole evaluation, on the Meta Motivo humanoid. Examples:

    python examples/motivo/run_episode.py --scenario scenarios/humanoid/h01_standby.yaml --seed 100 --config C \
        --trace results/motivo/h01_100_C.jsonl --record-frames results/motivo/frames_C
    python examples/motivo/run_episode.py --scenario scenarios/humanoid/h01_standby.yaml --seeds 100-199 \
        --out results/motivo/evaluation --split evaluation
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from runtime import make_backend

from nia.evaluation.runner import evaluate_scenario, parse_seeds, run_episode
from nia.evaluation.scenario import load_scenario


def frame_saver(directory: Path) -> Any:
    from PIL import Image

    directory.mkdir(parents=True, exist_ok=True)

    def on_step(i: int, env: Any) -> None:
        frame = env.render()
        if frame is not None:
            import numpy as np

            Image.fromarray(np.asarray(frame)).save(directory / f"f{i:05d}.png")

    return on_step


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", type=Path, required=True)
    ap.add_argument("--pack", type=Path, default=Path("profiles/humanoid_motivo"))
    ap.add_argument("--calibration", type=Path, default=Path("profiles/humanoid_motivo/calibration"))
    ap.add_argument("--model", default="facebook/metamotivo-S-1")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--config", choices=["A", "B", "C"], default="C")
    ap.add_argument("--trace", type=Path)
    ap.add_argument("--record-frames", type=Path)
    ap.add_argument("--seeds", help="evaluate many seeds, for example 100-199")
    ap.add_argument("--out", type=Path, default=Path("results/motivo"))
    ap.add_argument("--split", default="tuning")
    args = ap.parse_args()
    backend = make_backend(args.pack, args.calibration, args.model)
    scenario = load_scenario(args.scenario)
    if args.seeds:
        result = evaluate_scenario(backend, scenario, parse_seeds(args.seeds), out_dir=args.out,
                                   trace_seeds=[], split=args.split)
        print(json.dumps(result["verdicts"], indent=2, default=str))
        return
    res = run_episode(backend, scenario, args.seed, args.config, trace_path=args.trace,
                      on_step=frame_saver(args.record_frames) if args.record_frames else None)
    print(json.dumps({k: (None if v != v else v) for k, v in res.metrics.items()}, indent=2))


if __name__ == "__main__":
    main()
