# Nia progress ledger

Purpose: show, honestly and checkably, how Nia is improving. Every claim names the command that proves it. Update this file with every release.

## The evidence ladder

| Level | Meaning |
|---|---|
| L0 | Designed and documented |
| L1 | Built and tested in simulation or on synthetic data |
| L2 | Replayed on real recorded robot data (offline, shadow) |
| L3 | Run in shadow mode on a live robot (no authority) |
| L4 | Gating a real command path (tighten-only) |
| L5 | Independently reviewed, with feedback published |

## Where each capability stands (14 December 2026)

| Capability | Level | Proof | Next step |
|---|---|---|---|
| Rule engine, arbiter, tighten-only authority | L1 | `python scripts/dev.py check` | mutation testing, replay on real data |
| Evidence log (hash chain, signatures, tamper tests) | L1 | `python scripts/try_it.py` | key-management procedure, external review |
| Gymnasium wrapper (enforce, shadow, off) | L1 | tests in `tests/test_gym_wrapper.py` | real policy (Project Cortex or LeRobot arm) |
| Physics-derived limits for wheeled robots from a robot spec | L1 | `nia profile from-spec` | compare derived stopping distance with a measured one |
| Offline replay, calibration, fault injection | L1 | `python scripts/try_replay.py` | first real dataset (L2) |
| Muse advisor (cited reports, proposals, regression) | L1 | `tests/test_advisor.py` | run on a real evidence log |
| ROS 2 and fleet integrations | L0 | `NIA_INTEGRATION_RND.md` | shadow node in simulation |
| Safety case | L0 | `SAFETY_CASE_OUTLINE.md` | independent reviewer |

## Scoreboard

| Measure | Hackathon submission (4 Nov 2026) | Now |
|---|---|---|
| Automated tests | 189 | 231 passing, 1 skipped |
| Lint and strict type check on real tools | not run | clean (57 source files) |
| Licence, security policy, contributing guide | none | Apache-2.0, SECURITY.md, CONTRIBUTING.md |
| Continuous integration | none | running on GitHub: green on Windows, macOS and Linux (Python 3.11 to 3.13) as of 16 December 2026 |
| Results on real recorded robot data | none | none yet |
| Results on a real robot | none | none yet |
| Independent review | none | none yet |

## Log

- **4 Nov 2026:** hackathon submission: rule engine, wrapper, evidence log, toy-environment evaluation, advisor.
- **Nov to Dec 2026:** one-command setup and demo; ruff and strict mypy clean; Apache-2.0, security policy, CI; RobotForge spec-to-profile bridge; Phase A data tools (signal dictionary, derived signals, readers, `nia replay`, `nia calibrate`, fault injection, arm profile template).

## Next milestone

First **L2** result: replay a real recorded arm dataset, calibrate on one half of the episodes, report detection with injected faults on the other half, and publish the results with their limits. Then a lab shadow audit.

## How to update

For each release: change the level only when the proof exists and is reproducible; add a log line; never raise a level because something is designed, only because it was run.

## Update (16 December 2026)

- Hackathon-only work merged into main: a second evaluation after the acceleration rule (results/evaluation_v2), a real Muse advisor run with a citation check and a rule proposal (results/advisor), and a test that fails if a README number stops matching results/.
- To verify: python scripts/dev.py check, then read results/advisor/check.json and results/advisor/report.md.
