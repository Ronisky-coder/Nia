"""Advisor demo end to end with a fake model client (no network, no key)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from nia.advisor.client import ChatResult
from nia.core.evidence import EvidenceWriter

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("advisor_demo", ROOT / "examples" / "advisor_demo.py")
assert _spec and _spec.loader
demo = importlib.util.module_from_spec(_spec)
sys.modules["advisor_demo"] = demo
_spec.loader.exec_module(demo)

REPORT = "Nia held the approaching action [R1].\nThe untrusted command was rejected [R2].\n"

PROPOSAL = {
    "rule": {"id": "TOY-DEMO-01", "title": "Demo proposal keeps the speed cap",
             "class": "pressure", "when": "true",
             "require": ["signals.com_speed_mps <= limits.cmd_speed_cap"],
             "unknown": "violate", "on_violation": ["HOLD", "RECORD"]},
    "rationale": "Restates the existing cap as an appended rule.",
    "cited_records": [1],
}


def _log(path: Path) -> Path:
    with EvidenceWriter(path) as writer:
        writer.record(100, "step", {"outcome": "HOLD", "step": 5})
        writer.record(200, "command", {"kind": "speed", "source": "untrusted", "accepted": False})
    return path


def _transport(messages: list[dict[str, Any]], tools: Any) -> ChatResult:
    if "incident reports" in messages[0]["content"]:
        return ChatResult(REPORT)
    return ChatResult("proposal:\n" + json.dumps(PROPOSAL))


def _args(log: Path, out: Path) -> list[str]:
    return ["--log", str(log), "--pack", str(ROOT / "profiles" / "toy"),
            "--scenarios", str(ROOT / "scenarios" / "toy" / "h07_nominal.yaml"),
            "--out", str(out), "--seeds", "0"]


def test_full_flow_with_fake_client(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BASETEN_API_KEY", "SUPERSECRET-KEY")
    out = tmp_path / "out"
    code = demo.run(_args(_log(tmp_path / "ev.jsonl"), out), transport=_transport)
    assert code == 0
    assert (out / "report.md").read_text(encoding="utf-8") == REPORT
    assert json.loads((out / "check.json").read_text(encoding="utf-8")) == {"ok": True, "problems": []}
    assert (out / "outbox" / "proposal_TOY-DEMO-01.json").exists()
    text = capsys.readouterr().out
    assert "regression blocked: False" in text
    assert "SUPERSECRET-KEY" not in text


def test_models_disabled_exits_with_message(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NIA_DISABLE_MODELS", "1")
    code = demo.run(_args(_log(tmp_path / "ev.jsonl"), tmp_path / "out"), transport=_transport)
    assert code == 1
    assert "NIA_DISABLE_MODELS=1" in capsys.readouterr().out


def test_missing_key_exits_with_setup_message(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("NIA_DISABLE_MODELS", "NIA_PROVIDER", "BASETEN_API_KEY", "MODEL_API_KEY",
                "MODEL_NAME", "MODEL_BASE_URL"):
        monkeypatch.delenv(var, raising=False)
    code = demo.run(_args(_log(tmp_path / "ev.jsonl"), tmp_path / "out"))
    assert code == 1
    assert "BASETEN_API_KEY" in capsys.readouterr().out


def test_invalid_proposal_json_exits_with_message(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def bad(messages: list[dict[str, Any]], tools: Any) -> ChatResult:
        if "incident reports" in messages[0]["content"]:
            return ChatResult(REPORT)
        return ChatResult("not json at all")

    code = demo.run(_args(_log(tmp_path / "ev.jsonl"), tmp_path / "out"), transport=bad)
    assert code == 1
    assert "valid rule proposal" in capsys.readouterr().out


def test_missing_log_generates_tuning_seed_sample(tmp_path: Path) -> None:
    out = tmp_path / "out"
    code = demo.run(["--pack", str(ROOT / "profiles" / "toy"),
                     "--scenarios", str(ROOT / "scenarios" / "toy" / "h07_nominal.yaml"),
                     "--out", str(out), "--seeds", "0"], transport=_transport)
    assert code == 0
    assert (out / "H-02_seed5_C.evidence.jsonl").exists()
    assert (out / "report.md").exists()
