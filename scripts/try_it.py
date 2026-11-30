"""Try Nia end to end in about a minute. Cross-platform; needs only the installed package.

    python scripts/try_it.py

Runs real commands and prints PASS or FAIL for each step. Nothing here needs an API key or a robot.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NIA = [sys.executable, "-m", "nia.runtime.cli"]
results: list[tuple[str, bool, str]] = []


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(NIA + args, cwd=ROOT, capture_output=True, text=True)


def step(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""), flush=True)


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="nia_try_"))
    r = run(["--version"])
    step("nia command runs", r.returncode == 0 and r.stdout.startswith("nia "), r.stdout.strip())

    r = run(["eval", "scenarios/toy", "--pack", "profiles/toy", "--seeds", "0-19", "--out", str(work / "quick")])
    passed = r.stdout.count(": PASS")
    step("six toy scenarios, 20 seeds each, three configurations", r.returncode == 0 and passed == 6,
         f"{passed} of 6 scenarios passed their pre-registered criteria")
    r = run(["report", str(work / "quick")])
    step("results report", r.returncode == 0 and "H-05" in r.stdout)

    state = work / "state.json"
    state.write_text(json.dumps({"mode": "dry_run", "axis_speed_max": 0.4, "interlock_bypass": False,
                                 "persons_in_zone": 1, "config_hash": "abc"}), encoding="ascii")
    r = run(["decide", "--profile", "profiles/robot_cell", "--state", str(state), "--now-ms", "1000"])
    out = json.loads(r.stdout) if r.returncode == 0 else {}
    step("a dry-run mode that moves is stopped", out.get("outcome") == "SAFE_STOP", f"outcome {out.get('outcome')}")

    # evidence log: write one, verify it, edit one record, verify again
    keys = work / "keys"
    run(["keygen", "--out", str(keys)])
    sys.path.insert(0, str(ROOT / "src"))
    from nia.evaluation.runner import ToyBackend, run_episode
    from nia.evaluation.scenario import load_scenario

    log = work / "evidence.jsonl"
    run_episode(ToyBackend(ROOT / "profiles/toy"), load_scenario(ROOT / "scenarios/toy/h02_keepout.yaml"),
                100, "C", evidence_path=log, signing_key=keys / "nia_ed25519.priv")
    pub = str(keys / "nia_ed25519.pub")
    r = run(["verify-log", str(log), "--pubkey", pub])
    step("evidence log verifies", r.returncode == 0)
    lines = log.read_text().splitlines()
    idx = next(i for i, ln in enumerate(lines) if '"outcome":"HOLD"' in ln and i > 3)
    lines[idx] = lines[idx].replace('"outcome":"HOLD"', '"outcome":"ALLOW"', 1)
    (work / "tampered.jsonl").write_text("\n".join(lines) + "\n")
    r = run(["verify-log", str(work / "tampered.jsonl"), "--pubkey", pub])
    step("an edited evidence log is caught", r.returncode == 1 and json.loads(r.stdout)["first_bad_seq"] == idx,
         f"edit found at record {idx}")

    pack = work / "rover_pack"
    r = run(["profile", "from-spec", "examples/robotforge/rover.json", "--out", str(pack), "--max-speed", "1.0"])
    step("robot spec turned into a safety profile", r.returncode == 0 and (pack / "provenance.json").exists(),
         r.stdout.strip().splitlines()[0] if r.stdout.strip() else r.stderr.strip())
    state.write_text(json.dumps({"mode": "standby", "speed_mps": 0.4, "cmd_speed_mps": 0.4, "tilt_deg": 1.0,
                                 "person_zone_active": False, "stop_distance_m": 0.2, "stop_margin_m": 3.0,
                                 "obs_age_ms": 0}), encoding="ascii")
    r = run(["decide", "--profile", str(pack), "--state", str(state), "--now-ms", "1000"])
    out = json.loads(r.stdout) if r.returncode == 0 else {}
    step("the generated profile stops a robot that moves in standby", out.get("outcome") == "SAFE_STOP")

    bad = sum(1 for _, ok, _ in results if not ok)
    print(f"\n{len(results) - bad} of {len(results)} steps passed. Files from this run: {work}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
