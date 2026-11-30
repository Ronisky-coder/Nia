"""Developer tasks for Nia.

Windows-friendly replacement for a Makefile. Usage:

    python scripts/dev.py test
    python scripts/dev.py lint
    python scripts/dev.py typecheck
    python scripts/dev.py check   (lint, then typecheck, then test; stops at first failure)
    python scripts/dev.py bench   (stub until M3/M6)
    python scripts/dev.py eval    (stub until M3/M6)
"""

from __future__ import annotations

import argparse
import subprocess
import sys

# Packages held to the static gates. src/nia/advisor/run_agent.py is pre-existing, needs model
# credentials at import time, and is excluded from ruff and mypy in pyproject.toml.
TYPECHECK_TARGETS = [
    "src/nia/spec",
    "src/nia/core",
    "src/nia/runtime",
    "src/nia/adapters",
    "src/nia/advisor",
    "src/nia/lifecycle",
    "src/nia/sim",
    "src/nia/evaluation",
    "tests",
    "scripts",
]


def _run(cmd: list[str]) -> int:
    print("+ " + " ".join(cmd), flush=True)
    completed = subprocess.run(cmd, check=False)
    return completed.returncode


def cmd_test(_: argparse.Namespace) -> int:
    return _run([sys.executable, "-m", "pytest", "-q"])


def cmd_lint(_: argparse.Namespace) -> int:
    return _run([sys.executable, "-m", "ruff", "check", "."])


def cmd_typecheck(_: argparse.Namespace) -> int:
    return _run([sys.executable, "-m", "mypy", *TYPECHECK_TARGETS])


def cmd_check(args: argparse.Namespace) -> int:
    for step in (cmd_lint, cmd_typecheck, cmd_test):
        code = step(args)
        if code != 0:
            return code
    return 0


def cmd_bench(_: argparse.Namespace) -> int:
    print("STUB: benchmarks land with the simulator (M3) and final eval (M6).")
    return 0


def cmd_eval(_: argparse.Namespace) -> int:
    print("STUB: scenario evaluation lands with the simulator (M3).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nia developer tasks.")
    sub = parser.add_subparsers(dest="task", required=True)
    sub.add_parser("test", help="Run the test suite.").set_defaults(func=cmd_test)
    sub.add_parser("lint", help="Run ruff.").set_defaults(func=cmd_lint)
    sub.add_parser("typecheck", help="Run mypy.").set_defaults(func=cmd_typecheck)
    sub.add_parser("check", help="Run lint, typecheck, test; stop at first failure.").set_defaults(
        func=cmd_check
    )
    sub.add_parser("bench", help="Run benchmarks (stub).").set_defaults(func=cmd_bench)
    sub.add_parser("eval", help="Run scenario evaluation (stub).").set_defaults(func=cmd_eval)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    func = args.func
    return int(func(args))


if __name__ == "__main__":
    raise SystemExit(main())
