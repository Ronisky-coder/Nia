"""The nia command line: version, decide, keygen + verify-log, eval."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from nia.core.evidence import EvidenceWriter
from nia.runtime.cli import app

ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0 and result.stdout.startswith("nia ")


def test_decide_dry_run_motion_is_safe_stop() -> None:
    result = runner.invoke(app, [
        "decide", "--profile", str(ROOT / "profiles" / "robot_cell"),
        "--state", str(ROOT / "examples" / "state_sim01_dry_run_motion.json"), "--now-ms", "1000",
    ])
    assert result.exit_code == 0, result.stdout
    out = json.loads(result.stdout)
    assert out["outcome"] == "SAFE_STOP" and "R-MODE-01" in out["violated_rules"]


def test_keygen_then_verify_and_tamper(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    assert runner.invoke(app, ["keygen", "--out", str(keys)]).exit_code == 0
    log = tmp_path / "log.jsonl"
    with EvidenceWriter(log, signing_key=keys / "nia_ed25519.priv") as w:
        for i in range(5):
            w.record(i, "step", {"i": i})
    ok = runner.invoke(app, ["verify-log", str(log), "--pubkey", str(keys / "nia_ed25519.pub")])
    assert ok.exit_code == 0 and json.loads(ok.stdout)["ok"] is True
    lines = log.read_text().splitlines()
    lines[3] = lines[3].replace('"i":2', '"i":9')
    log.write_text("\n".join(lines) + "\n")
    bad = runner.invoke(app, ["verify-log", str(log), "--pubkey", str(keys / "nia_ed25519.pub")])
    assert bad.exit_code == 1 and json.loads(bad.stdout)["first_bad_seq"] == 3


def test_eval_command_runs_a_scenario(tmp_path: Path) -> None:
    result = runner.invoke(app, [
        "eval", str(ROOT / "scenarios" / "toy" / "h06_glitch.yaml"),
        "--pack", str(ROOT / "profiles" / "toy"), "--seeds", "0-4", "--out", str(tmp_path),
    ])
    assert result.exit_code == 0, result.stdout
    assert "H-06: PASS" in result.stdout and (tmp_path / "H-06.json").exists()
