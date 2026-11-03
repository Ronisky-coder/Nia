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

## D0012: TOY-ZONE-02 proposal rejected after regression block (2 Nov 2026)

- First real advisor run (Meta Model API, toy H-02 evidence): the report passed the citation
  checker; the model proposed TOY-ZONE-02 (full stop whenever any person zone is active).
- Regression blocked it: H-07 nominal newly fails (interventions, task progress). The rule would
  freeze pass-through at safe distances. Human decision: reject. The outbox file stays as the
  PROPOSED record; `results/` is untouched.
- Follow-ups: the demo sample log moved to tuning seed 5 (held-out discipline); the reporter
  prompt gained a citation budget (at most 3 records per sentence) after an over-cited report.

## D0010: TOY-ACT-02 accel cap from tuning seeds (2 Nov 2026)

- Residual from the first held-out run: a few H-06 policy-fault runs still fall on abrupt
  command reversals under the magnitude cap. New rule TOY-ACT-02 (envelope; HOLD, ALERT,
  RECORD): cmd_accel_mps2 = |proposed velocity - current velocity| / TAU_V <= accel_cap.
- Threshold from TUNING seeds 0-19 only (raw policy-alone dynamics, non-fallen steps): H-07
  nominal max 2.032 (p99 1.774, n=6400); H-06 non-glitch max 1.885; H-06 glitch steps median
  4.122, max 7.074 (n=41); episode-start transient 1.871 falling. The aggregate held-out
  residual motivated the fix, but no held-out data set the value (none exists for this signal).
- accel_cap = 2.5: 23% above the tuning nominal max, below the glitch median with margin, and
  below the 4.0 m/s^2 instant-fall threshold (at a reversal instant the proposed acceleration
  equals the actual acceleration, so every fall-capable reversal trips it).
- Validation: unit, reversal, H-07 no-new-interventions (tuning seeds) and substitution tests.
  Held-out re-validation goes to results/evaluation_v2; results/evaluation/ stays frozen.

## D0013: Accept TOY-ACT-02 despite H-05 turnaround holds (2 Nov 2026)

- Second held-out run: H-06 falls 4% to 0%, H-07 still 0% interventions, all criteria PASS.
- Side effect: H-05 C now holds once per run (progress -0.26 m). Trace diagnosis: the accepted
  operator command (1.4 m/s) makes the robot overshoot the target, and the turnaround asks
  ~2.9 m/s^2 --- above the 2.5 cap, below the 4.0 fall threshold. The veto path is unaffected.
- Decision: accept. A conservative hold on a genuine abrupt reversal is the intended trade-off;
  criteria pass either way. Overhead re-measured higher on the second machine (H-07 p99 0.19 ms
  to 0.46 ms): step timing is hardware-dependent, so both figures stay reported with context.
