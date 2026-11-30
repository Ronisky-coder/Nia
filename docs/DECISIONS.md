# Design decisions

## D0001: M0 scaffold choices (29 Oct 2026)

- Build backend: hatchling, per `docs/ARCHITECTURE.md` section 10.
- Task runner: `scripts/dev.py` (argparse + subprocess), no Makefile
  (Windows-first development).
- Smoke tests: one import test per package in `tests/test_<pkg>.py`, using
  `importlib` so the `eval` package does not shadow the builtin.
- Static gates: `ruff check` (E, F, I, UP) and strict `mypy`.
- `advisor/run_agent.py` is pre-existing and explicitly kept as is. It needs
  model credentials at import time, so it is excluded from the ruff/mypy
  configs and `advisor/` is not in the `dev.py typecheck` target list. The
  `advisor` package import itself is still smoke-tested. Revisit in M5.
- `bench` and `eval` tasks are stubs until M3/M6.

## D0002: src/ layout under nia.* (29 Oct 2026)

- All Python packages moved under `src/nia/`, so imports are `nia.core`,
  `nia.spec`, `nia.runtime`, `nia.adapters`, `nia.advisor`, `nia.lifecycle`,
  `nia.sim`. The scaffold's generic top-level names (`core`, `spec`,
  `runtime`, ...) would have landed in site-packages and collided with
  other projects.
- `eval` renamed to `nia.evaluation`: it shadowed the Python builtin.
- The wheel ships `packages = ["src/nia"]`. Non-Python folders
  (`profiles/`, `scenarios/`, `examples/`, `docs/`, `scripts/`, `tests/`,
  `workspace/`) stay at the repo root.
- `advisor/run_agent.py` moved to `src/nia/advisor/run_agent.py` unchanged.
  It is still excluded from the ruff/mypy configs and `nia.advisor` is
  still out of the `dev.py typecheck` targets. Revisit in M5.
- Console script `nia = "nia.runtime.cli:app"`: a minimal typer app with
  `--version` only (version read from the installed `nia-safety`
  distribution). CI installs with `pip install -e ".[dev]"` (quoted).
- Smoke tests import `nia.*`; `tests/test_eval.py` renamed to
  `tests/test_evaluation.py`. pytest uses `pythonpath = ["src"]` so the
  suite also runs without an installed wheel.

## D0003: Arbiter restrictiveness order (29 Oct 2026)

- Increasing restrictiveness: ALLOW < ALERT < MODIFY < HOLD < VETO <
  SAFE_STOP < HANDOVER.
- The arbiter returns the most restrictive outcome across all evaluated
  rules, so the combined output is never less restrictive than any single
  rule result (monotonic authority).
- Every rule runs on every cycle (no short-circuit): rule order cannot
  change the outcome, and evidence stays complete.
- ALERT is weakest (notify only, motion continues); MODIFY clamps but
  allows motion; HOLD pauses; VETO rejects the command; SAFE_STOP runs the
  profile's minimal-risk maneuver; HANDOVER is strongest because it ends
  autonomous operation entirely.

## D0004: YAML loading (30 Oct 2026)
- `yaml.safe_load` semantics through a loader that rejects duplicate mapping keys (a plain loader silently keeps the last one, which could change a limit or disable a rule). Errors name the file. Unquoted `true`/`false` in `when` and `require` are normalised to strings.

## D0005: Receive-time freshness, out-of-order rejection, fail-closed updates (30 Oct 2026)
- Signal timestamps are the runtime's receive time, not the sender's clock. Older-than-stored updates are ignored and counted. In non-strict mode (the wrapper) a wrong-typed value stores UNKNOWN and counts a fault instead of raising.

## D0006: Wrapper authority (30 Oct 2026)
- The wrapper may only pass the policy action, substitute the fallback, or end the episode. MODIFY is treated as ALERT in v3 (clamping a humanoid's joint actions breaks balance). SAFE_STOP latches until an authorised release with a clear last decision; HOLD has hysteresis. Shadow mode records `would_substitute` without intervening.

## D0007: Rule-engine hardening (30 Oct 2026)
- `unknown: ignore` is a load error on integrity, permit, change, envelope and uncertainty rules and with any outcome stronger than ALERT. An empty rule pack is a load error unless explicitly allowed. `commands.*` is a runtime scope. Decisions carry `unknown_signals` and per-rule results.

## D0008: Judge the proposed action (30 Oct 2026)
- Tests showed a hold released after the robot stopped, so it crept back toward the person. The extractor now derives the stop margin from the closing speed the policy is asking for (humanoid: calibrated prompt speed along the last heading), so a hold persists while the policy would still approach.

## D0009: Tooling (30 Oct 2026)
- Ruff line length 120. Mypy strict on `src`; relaxed annotations for tests. `cryptography` and `pyyaml` are runtime dependencies; Pillow is optional (`viz`).

## D0013: Licence (Phase 0)
- Apache-2.0: permissive, with an explicit patent grant, widely accepted by integrators and platform teams, and compatible with an open-core business (engine and formats open; services paid). Contributions are accepted under the same licence with a DCO sign-off. Names and logos are not licensed. Not legal advice: review with a lawyer before commercial agreements.
