"""The advisor demo script, with a fake client (no network)."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

from nia.advisor.client import AdvisorClient, ChatResult

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("advisor_demo", ROOT / "examples" / "advisor_demo.py")
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
sys.modules["advisor_demo"] = demo
spec.loader.exec_module(demo)


def _good(messages: list[dict[str, Any]], tools: Any) -> ChatResult:
    ids = re.findall(r"\bR(\d+) t=", messages[-1]["content"])
    return ChatResult(f"## What happened\nNia held the robot [R{ids[1]}].\n")


def test_demo_saves_report_and_check(tmp_path: Path) -> None:
    code = demo.main(["--out", str(tmp_path), "--pack", str(ROOT / "profiles/toy"),
                      "--scenario", str(ROOT / "scenarios/toy/h02_keepout.yaml")],
                     client=AdvisorClient(transport=_good))
    assert code == 0
    check = json.loads((tmp_path / "check.json").read_text())
    assert check["ok"] and check["attempts"] == 1 and (tmp_path / "report.md").exists()
    assert "key" not in (tmp_path / "run.json").read_text().lower()


def test_demo_reports_failure_when_model_never_cites(tmp_path: Path) -> None:
    bad = AdvisorClient(transport=lambda m, t: ChatResult("It went fine.\n"))
    code = demo.main(["--out", str(tmp_path), "--pack", str(ROOT / "profiles/toy"),
                      "--scenario", str(ROOT / "scenarios/toy/h02_keepout.yaml"), "--attempts", "2"],
                     client=bad)
    assert code == 1 and json.loads((tmp_path / "check.json").read_text())["attempts"] == 2
