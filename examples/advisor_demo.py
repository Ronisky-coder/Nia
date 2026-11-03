"""Run the Muse advisor on a real evidence log (MUSE_PROMPT T5).

Given an evidence log, a profile directory and an output folder, this script loads the log,
generates a cited incident report with AdvisorClient (key from the environment), runs the
citation check, drafts one rule proposal into the outbox, and prints the regression outcome
of check_proposal on the toy scenarios.

    pip install -e ".[advisor]"
    set BASETEN_API_KEY=...  (or NIA_PROVIDER=meta with MODEL_API_KEY/MODEL_NAME)
    python examples/advisor_demo.py --log results/advisor/H-02_seed100_C.evidence.jsonl --pack profiles/toy

Omit --log to first generate a sample evidence log (toy H-02, tuning seed 5, config C).
Exits 1 with a clear message when NIA_DISABLE_MODELS=1 or no key is configured.
The key is never printed or logged.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from nia.advisor.client import AdvisorClient, ModelsDisabled, Transport, config_from_env
from nia.advisor.proposals import ProposalError, draft_proposal, write_to_outbox
from nia.advisor.reporter import generate_report
from nia.core.evidence import read_records
from nia.core.rules import RuleLoadError
from nia.evaluation.runner import ToyBackend, parse_seeds, run_episode
from nia.evaluation.scenario import Scenario, load_scenario
from nia.lifecycle.regression import check_proposal
from nia.spec.loader import LoadError

ROOT = Path(__file__).resolve().parents[1]
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")


def _sample_log(out: Path) -> Path:
    log = out / "H-02_seed5_C.evidence.jsonl"
    print(f"no --log given; generating a sample evidence log at {log}")
    run_episode(ToyBackend(ROOT / "profiles" / "toy"),
                load_scenario(ROOT / "scenarios" / "toy" / "h02_keepout.yaml"),
                5, "C", evidence_path=log)
    return log


def _compact(rec: dict[str, Any]) -> str:
    return f"R{rec['seq']} t={rec['t_ms']}ms {rec['type']}: " + json.dumps(rec["body"], sort_keys=True)


def _load_scenarios(path: Path) -> list[Scenario]:
    files = sorted(path.glob("*.yaml")) if path.is_dir() else [path]
    if not files:
        raise LoadError(f"{path}: no scenario files found")
    return [load_scenario(f) for f in files]


def run(argv: list[str] | None = None, *, transport: Transport | None = None) -> int:
    """Run the demo; return the process exit code (tests inject a fake transport)."""
    ap = argparse.ArgumentParser(description="Run the Muse advisor on an evidence log.")
    ap.add_argument("--log", type=Path, default=None, help="Evidence log (JSON Lines).")
    ap.add_argument("--pack", type=Path, default=ROOT / "profiles" / "toy")
    ap.add_argument("--scenarios", type=Path, default=ROOT / "scenarios" / "toy")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "advisor")
    ap.add_argument("--seeds", default="0-3")
    ap.add_argument("--max-records", type=int, default=80,
                    help="Most recent log records shown to the model.")
    a = ap.parse_args(argv)
    out: Path = a.out
    out.mkdir(parents=True, exist_ok=True)
    log = a.log or _sample_log(out)
    try:
        records = read_records(log)
    except (OSError, ValueError) as exc:
        print(f"cannot read evidence log {log}: {exc}")
        return 1
    for rec in records:
        if not isinstance(rec, dict) or any(k not in rec for k in ("seq", "t_ms", "type", "body")):
            print(f"{log} is not an evidence log (bad record: {str(rec)[:80]})")
            return 1
    visible = [r for r in records if r.get("type") != "checkpoint"][-max(1, a.max_records):]
    print(f"loaded {len(records)} records from {log} (showing the model {len(visible)})")
    if transport is None:
        try:
            config = config_from_env()
        except KeyError as exc:
            print(f"no model key configured (missing {exc}); set BASETEN_API_KEY,")
            print("or NIA_PROVIDER=meta with MODEL_API_KEY and MODEL_NAME.")
            return 1
        except ValueError as exc:
            print(f"bad advisor config: {exc}")
            return 1
        client = AdvisorClient(config)
    else:
        client = AdvisorClient(transport=transport)
    try:
        report, check = generate_report(client, visible)
    except ModelsDisabled:
        print("NIA_DISABLE_MODELS=1: model calls are switched off. Unset it and set BASETEN_API_KEY "
              "(NIA_PROVIDER=baseten) or MODEL_API_KEY/MODEL_NAME (NIA_PROVIDER=meta) to run.")
        return 1
    report_path = out / "report.md"
    check_path = out / "check.json"
    report_path.write_text(report, encoding="utf-8")
    check_path.write_text(json.dumps({"ok": check.ok, "problems": list(check.problems)}, indent=2),
                          encoding="utf-8")
    print(f"report check: {'PASS' if check.ok else 'FAIL'} ({len(check.problems)} problems)")
    for problem in check.problems:
        print(f"  check: {problem}")
    print(f"wrote {report_path} and {check_path}")
    try:
        profile_text = (a.pack / "profile.yaml").read_text(encoding="utf-8") + "\n" + (
            a.pack / "rules.yaml").read_text(encoding="utf-8")
    except OSError as exc:
        print(f"cannot read profile in {a.pack}: {exc}")
        return 1
    try:
        proposal = draft_proposal(client, profile_text, "\n".join(_compact(r) for r in visible))
    except ModelsDisabled:
        print("NIA_DISABLE_MODELS=1: model calls are switched off.")
        return 1
    except ProposalError as exc:
        print(f"the model did not return a valid rule proposal: {exc}")
        return 1
    if not ID_RE.match(proposal.rule.id):
        print(f"proposal id {proposal.rule.id!r} is not a safe file stem; refusing to write it")
        return 1
    outbox_path = write_to_outbox(proposal, out / "outbox")
    print(f"proposal {proposal.rule.id} -> {outbox_path} (needs human review and signing)")
    try:
        scenarios = _load_scenarios(a.scenarios)
    except (OSError, LoadError) as exc:
        print(f"cannot load scenarios from {a.scenarios}: {exc}")
        return 1
    try:
        seeds = parse_seeds(a.seeds)
    except ValueError:
        print(f"bad --seeds value: {a.seeds!r} (use 0-3 or 0,1,2)")
        return 1
    if not seeds:
        print("no seeds selected")
        return 1
    try:
        outcome = check_proposal(a.pack, proposal, scenarios, seeds)
    except RuleLoadError as exc:
        print(f"proposal rule does not compile against {a.pack}: {exc}")
        return 1
    print(f"regression blocked: {outcome.blocked}")
    for key in outcome.newly_failing:
        print(f"  newly failing: {key}")
    for key in outcome.newly_passing:
        print(f"  newly passing: {key}")
    if not outcome.newly_failing and not outcome.newly_passing:
        print("  no verdict changes")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
