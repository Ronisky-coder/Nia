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

## [Unreleased] RobotForge bridge

### Added
- `nia profile from-spec`: derive a Nia profile, rules and `provenance.json` from a RobotForge robot spec (wheeled ground robots). Every limit is labelled derived, assumed or input; limits that cannot be derived are listed and their rules omitted. `StopCalculator` for extractors. Docs: `docs/ROBOTFORGE_INTEGRATION.md`.
