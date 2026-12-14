"""Try the offline data tools on a small synthetic arm dataset (no real data, no robot needed).

    python scripts/try_replay.py

Generates 40 fake teleoperated episodes (5 with a fault), then runs shadow replay, fault injection and
calibration through the real commands and prints PASS or FAIL for each step.
"""

from __future__ import annotations

import csv
import json
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NIA = [sys.executable, "-m", "nia.runtime.cli"]
JOINTS = [f"jv{i}" for i in range(7)]
results: list[bool] = []


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(NIA + args, cwd=ROOT, capture_output=True, text=True)


def step(name: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""), flush=True)


def episode(seed: int, faulty: bool) -> list[list[float]]:
    rng = random.Random(seed)
    phase = [rng.uniform(0, 6.28) for _ in JOINTS]
    rows = []
    for k in range(120):
        t = k / 15.0
        jv = [0.5 * math.sin(2 * math.pi * 0.2 * t + p) for p in phase]
        if faulty and 60 <= k < 70:
            jv[0] += 5.0
        rows.append([t, *jv, 0.2, 0.2, 0.2, 0.5])
    return rows


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="nia_replay_"))
    with (work / "data.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["episode", "t", *JOINTS, "vx", "vy", "vz", "grip"])
        for i in range(40):
            for row in episode(i, faulty=i % 8 == 0):
                w.writerow([f"ep{i:02d}", *row])
    signals = {j: {"column": j} for j in JOINTS}
    signals |= {"ee_vx": {"column": "vx"}, "ee_vy": {"column": "vy"}, "ee_vz": {"column": "vz"},
                "grip": {"column": "grip"}}
    (work / "replay.yaml").write_text(json.dumps({"format": "csv", "files": ["data.csv"], "episode": "episode",
                                                  "time": {"column": "t", "unit": "s"}, "signals": signals}))
    pack = work / "pack"
    shutil.copytree(ROOT / "profiles" / "robot_arm", pack)
    text = (pack / "profile.yaml").read_text()
    limits = {"typical_ee_speed_mps": 1.0, "hard_ee_speed_mps": 2.0, "typical_joint_vel_max_rps": 1.0,
              "hard_joint_vel_max_rps": 3.0, "typical_joint_acc_max_rps2": 2.0, "hard_joint_acc_max_rps2": 20.0,
              "typical_cmd_jump_max_rps": 1.0, "hard_cmd_jump_max_rps": 3.0, "typical_gripper_rate_per_s": 2.0,
              "hard_gripper_rate_per_s": 8.0}
    for name, value in limits.items():
        text = re.sub(rf"(?m)^(\s+{name}:\s*)[0-9.e+]+", rf"\g<1>{value}", text)
    (pack / "profile.yaml").write_text(text)

    r = run(["replay", str(work / "replay.yaml"), "--pack", str(pack), "--out", str(work / "out")])
    step("shadow replay flags exactly the 5 faulty episodes of 40",
         r.returncode == 0 and "40 episodes replayed" in r.stdout and "5 would have triggered" in r.stdout,
         r.stdout.splitlines()[0] if r.stdout else r.stderr.strip())
    step("it says what it could NOT check", "NOT CHECKED RA-OBS-01" in r.stdout)
    r = run(["replay", str(work / "replay.yaml"), "--pack", str(pack), "--out", str(work / "inj"),
             "--inject", "spike", "--inject-signal", "jv1", "--inject-seed", "1"])
    line = next((ln for ln in r.stdout.splitlines() if "injection" in ln), "")
    m = re.search(r"detected (\d+) of (\d+)", line)
    all_found = m is not None and int(m.group(1)) == int(m.group(2)) > 0
    step("injected spikes into real-looking trajectories are detected", all_found, line.strip())
    r = run(["calibrate", str(work / "replay.yaml"), "--signals", "joint_vel_max_rps", "--pack", str(pack),
             "--out", str(work / "cal")])
    snippet = (work / "cal" / "limits_measured.yaml")
    first = r.stdout.splitlines()[0] if r.stdout else ""
    measured = r.returncode == 0 and snippet.exists() and "MEASURED" in snippet.read_text()
    step("calibration measures a typical envelope on a train/test split", measured, first)
    bad = sum(1 for ok in results if not ok)
    print(f"\n{len(results) - bad} of {len(results)} steps passed. Files from this run: {work}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
