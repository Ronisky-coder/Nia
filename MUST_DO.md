# MUST DO (read this first)

> **No earlier repo on your machine? Start with `START_HERE.md`: it has every command from zero.**

This package, `Nia/`, is the whole project: code, 191 tests, profiles, scenarios, results, a demo video, docs, and the prompt for Muse. Copy its contents **over your existing repo** (keep your `.git` folder). Everything below is in the order that protects the submission.

**Deadline: Wednesday 4 November, 9:00 PM ET = 5:00 AM Thursday 5 November in Kenya. Submit the evening before, Kenya time.**

## Ground rules (do not break these)

1. **Say only what was run.** Toy-environment numbers are never Motivo numbers. Any claim in the README, video or form must exist in `results/`.
2. **Meta Motivo is a third-party, non-commercial (CC BY-NC) test subject.** Never import it from `src/nia`, never ship its weights, keep the third-party notice in the README.
3. **No certification, compliance or Meta-endorsement claims, anywhere.**
4. **Thresholds are set on tuning seeds (0 to 19) and committed before the held-out seeds (100 to 199) run, once.** If you change a rule after seeing held-out results, write a second results folder and report both.
5. **Never commit keys, `.env`, `.venv*`, or the `pip-*` temp folders** in your repo root (delete them).

## The must-do list

| # | Do | Time | Gate (must be true before moving on) |
|---|---|---|---|
| 1 | Copy the package over your repo; delete the `pip-*` folders; replace `.gitignore` with the one here (it is clean: no BOM, no CRLF) | 10 min | `git status` shows no `.venv`, `.env`, `pip-*` |
| 2 | `pip install -e ".[dev]"`, then `python -m ruff check . --fix`, then `python scripts/dev.py check` | 20 min | check is green. If not, give Muse **Task T1** in `MUSE_PROMPT.md` |
| 3 | `git add .` and `git commit -m "Nia v3"`; push to a GitHub repo; open it logged-out | 15 min | the README renders; no secrets |
| 4 | Choose a licence and put it in `LICENSE` (Apache-2.0 is the suggestion in the design docs; your call) | 5 min | `LICENSE` is real text |
| 5 | Ask Meta in `#questions`: "May we use Meta Motivo (CC BY-NC 4.0) as a test subject in a startup-track demo?" | 5 min | an answer, or proceed carefully and keep it optional |
| 6 | **Motivo smoke test** in a separate venv (`examples/motivo/README.md`); paste the output into `docs/MOTIVO_FACTS.md` | 30 min | observation and action sizes known, MuJoCo handle found, render works or not |
| 7 | Fix `MujocoStateReader` if the facts differ (give Muse **Task T3**); run `calibrate.py`; copy the envelope into `profiles/humanoid_motivo/profile.yaml`; write pass criteria in `scenarios/humanoid/*.yaml`; commit | 2 to 4 h | calibration file committed; criteria committed |
| 8 | Held-out run, once per scenario: seeds 100-199 (`docs/EXPERIMENT_PROTOCOL.md`); `nia report` | 1 to 3 h | `results/motivo/evaluation/SUMMARY.md` exists |
| 9 | Record frames for seed 100 (configs B and C) and rebuild the video with the Motivo clips | 1 h | clips show real Motivo frames |
| 10 | Run the advisor once on a real evidence log with your Baseten key; save the report in `results/` (Muse **Task T5**) | 30 min | a report that passes the citation checker |
| 11 | Update the README Evidence section and the video narration with numbers from `results/` only | 30 min | every number traceable |
| 12 | Record your voice-over (`video/NARRATION.md`), upload the video, fill the form from `docs/SUBMISSION_DRAFT.md`, test the repo logged-out, submit | 1 h | submitted before the evening of 4 November, Kenya time |

## If Motivo will not run on your machine

Do not stall. Ship the toy-backend results exactly as labelled, say the Motivo integration is written and tested against a fake humanoid but not run on the real model, and keep the demo video as built (`video/Nia_demo_3min.mp4`). The wrapper, rules, evidence, evaluation and advisor are real and tested either way. An honest smaller claim beats a risky bigger one.

## Cut order if time runs short

First cut: ROS 2 and LeRobot stubs, H-06 and H-07 on Motivo, extra figures. Never cut: tests green, the held-out run discipline, evidence verification, honest README, the video.

## What I could not verify before handing this to you

Real pydantic, hypothesis, ruff and mypy were replaced by small stand-ins when the tests ran, so a few lint or type findings are possible (Task T1). Nothing was run against real Meta Motivo, HumEnv, MuJoCo or PyTorch, or against the Baseten or Meta API. Windows behaviour of the new code was not tested.

## Files you will use most

`README.md` (the pitch, honest), `MUSE_PROMPT.md` (what to give Muse), `docs/EXPERIMENT_PROTOCOL.md`, `docs/MOTIVO_FACTS.md`, `docs/SUBMISSION_DRAFT.md`, `docs/SCALE_PATHWAY.md`, `video/` (video, generator, narration), `results/` (everything measured).
