# Changelog

All notable user-visible changes are recorded here. Format follows
Keep a Changelog; versions follow Semantic Versioning.

## [Unreleased]

### Added

- M0 scaffold: package layout (`spec`, `core`, `runtime`, `adapters`,
  `profiles`, `advisor`, `lifecycle`, `sim`, `eval`, `examples`, `scripts`,
  `tests`), `pyproject.toml` (hatch, Python 3.11), `scripts/dev.py` task
  runner (`test`, `lint`, `typecheck`, `bench`/`eval` stubs), CI on Ubuntu
  and Windows, and one import smoke test per package.
- `nia` console script with `nia --version` (minimal typer app in
  `src/nia/runtime/cli.py`).
- `scenarios/` folder for deterministic scenario specs (YAML).
- `python scripts/dev.py check`: runs `lint`, `typecheck` and `test` in
  order, stopping at the first failure.
- M1 safety core: `nia.spec` models (`MachineProfile`, `Signal`, `Rule`,
  `Decision`) with JSON Schema export; `nia.core` SafetyState
  (three-valued logic, per-signal freshness), bounded rule evaluator for
  the section 6.2 format, and monotonic arbiter; `robot_cell` profile with
  rules R-MODE-01, R-BYP-01, R-LONE-01 and R-CHG-01 (every number a
  placeholder to be calibrated).

### Changed

- Restructured into an installable `src/` package: all Python code moved
  under `src/nia/` (imports are now `nia.core`, `nia.spec`, ...), and `eval`
  renamed to `nia.evaluation` (it shadowed a Python builtin). The wheel
  ships only `src/nia`; non-Python folders (`profiles/`, `scenarios/`,
  `examples/`, `docs/`, `scripts/`, `tests/`, `workspace/`) stay at the
  repo root. `advisor/run_agent.py` moved unchanged to
  `src/nia/advisor/run_agent.py`.

- Chose Apache-2.0 as the project licence (`LICENSE`); README and package metadata updated.
- Qualified the overhead claim: 0.09 ms median / 0.19 ms p99 are the nominal-scenario (H-07) config C medians; p99 medians range 0.16-0.26 ms across scenarios (all from `results/evaluation/H-*.json`).
- Added a synthetic voice-over stage to `video/make_demo_video.py` (offline Windows speech engine, no network) synced to the timeline, plus `video/voiceover.wav` (177.5 s). One module builds the silent video, the voice-over, and the narrated MP4 (`--no-narrate`, `--wav-only`, `--dry-run`, `--ffmpeg` supported); `video/Nia_demo_3min_narrated.mp4` verified (h264 + aac, 177.5 s).
- Closing slide now shows the repo URL (https://github.com/Ronisky-coder/Nia); video rebuilt and verified.
- Fixed every lint and type finding (ruff 22, mypy 13 + invalid config): `python scripts/dev.py check` is green (ruff, mypy strict on 52 files, 175 tests pass). No behavior change, no tests weakened.
- Added `examples/advisor_demo.py`: runs the Muse advisor on an evidence log (report + citation check into `results/advisor/`), drafts one rule proposal to the outbox, and prints the regression outcome on the toy scenarios. Exits cleanly under `NIA_DISABLE_MODELS=1`; the key is never printed.
- Advisor follow-ups from the first real run: TOY-ZONE-02 rejected after its regression block (D0012); the demo sample log moved to tuning seed 5; the reporter prompt gained a citation budget (at most 3 records per sentence).
- Added `tests/test_readme_numbers.py`: every number in the README Evidence section and 30-second bullets is asserted against `results/evaluation/*.json` to the printed precision; hand-edited numbers fail the suite.
- Added TOY-ACT-02 (command-acceleration cap, D0010) for the H-06 residual reversals; a second held-out evaluation into `results/evaluation_v2/` re-validates it (`results/evaluation/` stays frozen).
- Second held-out run complete: H-06 falls 4% to 0% with H-07 still clean; H-05 gains one brief turnaround hold per run (accepted, D0013). README and the number guard cover both runs.
- Demo video layout fixes (verified frame by frame): scenario-card titles wrap instead of clipping; the how-it-works principles moved to a subtitle strip clear of the diagram. No numbers or timing changed.
- Filled `docs/FEEDBACK.md` and `docs/META_USAGE.md` from the two Meta Model API demo runs (qualitative; latency not measured).
- Release staging: `nia-1.0/` holds the shippable tree (dev-process docs excluded); install via `pip install nia-safety` (release 0.1.0 on PyPI).

## [Unreleased] 30 Oct 2026

### Added
- Rule engine: `commands.*` scope, `unknown: ignore` restrictions, empty-pack check, decisions with `unknown_signals` and per-rule results.
- YAML loader (duplicate keys rejected), `load_pack`, `NiaGymWrapper` with toy environment, tamper-evident signed evidence log, trace format.
- Evaluation: scenarios, injectors, metrics, bootstrap statistics, A/B/C runner, report, video compositor.
- Advisor: provider-switching client, cited incident reports with checker, rule proposals, regression that blocks harmful proposals.
- `humanoid_motivo` and `toy` profiles; Motivo example (`examples/motivo`); docs: scale pathway, experiment protocol, Motivo facts template.
- CLI: `decide`, `verify-log`, `keygen`, `eval`, `report`, `compose`.

### Changed
- `SafetyState.update` ignores out-of-order readings and (non-strict) stores UNKNOWN on wrong types. README rewritten.
