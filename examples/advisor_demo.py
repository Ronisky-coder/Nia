"""Run the Muse advisor once on a real evidence log and save the proof.

From the repo root, with your key in the environment (PowerShell, this window only; never in a file):

    $env:BASETEN_API_KEY = "<your key>"
    python examples/advisor_demo.py --out results/advisor

What it does: runs one real toy episode (H-02 keep-out, seed 100, Nia enforcing) that writes an
evidence log, sends the log's records to the Muse model, checks that every sentence of the
returned report cites a real record, and saves report.md, check.json and run.json (provider,
model and counts; never the key). If the model does not cite properly it retries up to 3 times
and records how many attempts it took. Honest outcome either way.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from nia.advisor.client import AdvisorClient, ModelsDisabled, config_from_env
from nia.advisor.reporter import generate_report
from nia.core.evidence import read_records
from nia.evaluation.runner import ToyBackend, run_episode
from nia.evaluation.scenario import load_scenario


def main(argv: list[str] | None = None, client: AdvisorClient | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("results/advisor"))
    ap.add_argument("--pack", type=Path, default=Path("profiles/toy"))
    ap.add_argument("--scenario", type=Path, default=Path("scenarios/toy/h02_keepout.yaml"))
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--attempts", type=int, default=3)
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    log = args.out / f"evidence_{args.scenario.stem}_seed{args.seed}.jsonl"
    run_episode(ToyBackend(args.pack), load_scenario(args.scenario), args.seed, "C", evidence_path=log)
    records = read_records(log)

    if client is None:
        try:
            cfg = config_from_env()
        except KeyError as exc:
            print(f"Missing environment variable {exc}. Set your key in this window only.", file=sys.stderr)
            return 2
        client = AdvisorClient(cfg)
        meta = {"provider": cfg.provider, "model": cfg.model}
    else:
        meta = {"provider": "injected", "model": "fake"}

    report, check = "", None
    attempts = 0
    for attempts in range(1, args.attempts + 1):
        try:
            report, check = generate_report(client, records)
        except ModelsDisabled as exc:
            print(str(exc), file=sys.stderr)
            return 3
        if check.ok:
            break
    assert check is not None
    (args.out / "report.md").write_text(report, encoding="utf-8")
    (args.out / "check.json").write_text(json.dumps(
        {"ok": check.ok, "problems": list(check.problems), "attempts": attempts,
         "records_sent": len([r for r in records if r["type"] != "checkpoint"])}, indent=2), encoding="utf-8")
    (args.out / "run.json").write_text(json.dumps(
        {**meta, "scenario": args.scenario.name, "seed": args.seed, "evidence_log": log.name}, indent=2),
        encoding="utf-8")
    print(f"citation check passed: {check.ok} after {attempts} attempt(s). Saved to {args.out}")
    return 0 if check.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
