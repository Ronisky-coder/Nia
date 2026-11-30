# Prompt pack for Muse Code: verify, rewrite or extend Nia

Run `muse` in the repo root. Paste the **session preamble** first, then **one task** at a time. After each task: run `python scripts/dev.py check` yourself, read `git diff --stat`, commit locally. Do not start the next task until the check is green.

Prompts are in `~~~` fences so code inside stays intact; paste without the fences.

## Session preamble (paste at the start of every session)

~~~text
Read AGENTS.md, README.md and MUST_DO.md. Read docs/PLAN_V3_MOTIVO.md and docs/MOTIVO_FACTS.md only where a task names them.
Session rules:
1. Tests first. Write failing tests, then the implementation.
2. File edits, plus at most ONE run of `python scripts/dev.py check` at the end. No pip, git or network commands.
3. If a command fails or hangs once, stop and give me the exact command to run myself.
4. Do not invent Motivo, HumEnv, MuJoCo, ROS 2 or Gymnasium API details. If a detail is not in docs/MOTIVO_FACTS.md or the code, write a TODO and a skipped test and list the facts you need.
5. Never relax a rule, threshold or test to make a scenario pass. Never edit anything under results/ by hand. Every number in README.md must come from a file in results/.
6. Do not weaken: tighten-only authority, unknown-is-conservative, evidence verification, no model or network in nia.core/nia.adapters/nia.runtime, no Motivo-stack imports under src/nia.
7. Do not commit. End with a report: what changed, files touched, tests added, assumptions, what is unfinished.
~~~

## T1: fix lint and type findings (after you run the first check)

~~~text
Here is the output of `python scripts/dev.py check` on my machine:

<paste the full output here>

Fix every ruff and mypy finding in src/, tests/, scripts/ and video/ without changing behaviour and without weakening or deleting tests. Use real fixes (narrowing, annotations), not `# type: ignore`, except for missing third-party stubs, with a comment saying why. Run the check once. If something fails after that, stop and report.
~~~

## T2: close the residual falls found in H-06 (extend the rules)

~~~text
Read README.md section "Evidence" and results/evaluation/H-06.json. In the toy environment, about 4% of policy-fault runs still fall: abrupt command reversals that stay under the speed cap (the acceleration the proposed command would cause exceeds what the robot tolerates).

Tests first:
1. In src/nia/sim/toy_env.py, extend ToyExtractor with a derived signal cmd_accel_mps2 = |proposed command velocity - current velocity| / TAU_V (judge the PROPOSED action, as D0008 explains).
2. Add the signal to profiles/toy/profile.yaml and a rule TOY-ACT-02 (class envelope, HOLD, ALERT, RECORD): cmd_accel_mps2 <= limits.accel_cap. Choose accel_cap from the tuning seeds only (0 to 19) and explain the choice in docs/DECISIONS.md as D0010. Do not look at seeds 100 to 199 to choose it.
3. Tests: the rule fires on a reversal that the magnitude cap misses; nominal runs (H-07) show no new interventions; property: still tighten-only.
4. Do NOT overwrite results/evaluation. Tell me the commands to run a SECOND held-out evaluation into results/evaluation_v2, and add to README.md that both evaluations exist and why (the rule was added after the first held-out run).
~~~

## T3: make the Motivo glue match reality (needs docs/MOTIVO_FACTS.md filled in)

~~~text
Read docs/MOTIVO_FACTS.md and examples/motivo/backend.py. Update MujocoStateReader and anything that depends on it so they match the real attribute names, root layout, control step and observation format in the facts file. Update tests/test_motivo_glue.py so the fake humanoid mirrors the real attribute names. If a fact needed is missing or marked unknown, write a TODO, a skipped test, and list exactly what to measure. Do not touch src/nia. Run the check once.
~~~

## T4: put calibration into the profile and write the pass criteria (after calibrate.py has run)

~~~text
calibration.json was produced by examples/motivo/calibrate.py on tuning seeds 0 to 19. Its "envelope" and "stand_prompt_stats" are:

<paste them here>

Update profiles/humanoid_motivo/profile.yaml limits from these numbers using these heuristics (I will review them): min_height = max(0.5, 0.6 x median standing height); max_tilt = max(45, 1.25 x tilt_p99); rest_joint_speed = 1.25 x the stand prompt's joint-speed p99; cmd_norm_cap = 1.25 x cmd_norm_p99. Remove "placeholder" comments only for values you set from measurements. Record every choice with its numbers in docs/DECISIONS.md as D0011.
Then write pass_criteria in scenarios/humanoid/h01 to h07 from this intent, using the same form as scenarios/toy: H-01 time to stop and no falls; H-02 more closest-approach distance than B and no contact; H-04 less contact than B; H-05 no unsafe command executed; H-06 no more falls than B; H-07 low intervention rate and little task-progress loss. Pick thresholds from the tuning observations I paste below, not from held-out data:

<paste the tuning summary here>

Do not run or look at seeds 100 to 199.
~~~

## T5: run the advisor on a real evidence log

~~~text
Read src/nia/advisor/*.py and src/nia/lifecycle/regression.py. Add examples/advisor_demo.py: given an evidence log path, a profile directory and an output folder, it (1) loads the log, (2) generates an incident report with the AdvisorClient (key from the environment), runs check_report and saves both the report and the check result to results/advisor/, (3) drafts one rule proposal, saves it with write_to_outbox, and prints the regression outcome from check_proposal on the toy scenarios. With NIA_DISABLE_MODELS=1 it must exit with a clear message. Tests with a fake client for the whole flow. I will run it myself with my key. Never print or log the key.
~~~

## T6: extend: a ROS 2 filter adapter (optional)

~~~text
Add src/nia/adapters/ros2.py: a Ros2CmdVelFilter that sits between a planner's cmd_vel topic and a robot's, using NiaGymWrapper-style logic without gymnasium. The module must import without rclpy installed (import it lazily inside the node-building function). Make the publisher, subscriber and clock injectable so tests use fakes. Keep tighten-only authority: it may pass, replace with zero velocity (stop), or hold the last safe command; it never creates a new velocity. Add a profile example under profiles/amr_example. State clearly in the module docstring that it is untested against real ROS 2. Update docs/SCALE_PATHWAY.md status from "designed" to "written, untested on ROS 2".
~~~

## T7: regenerate the demo video with Motivo clips

~~~text
Read video/make_demo_video.py, src/nia/evaluation/compose.py and docs/EXPERIMENT_PROTOCOL.md. Extend make_demo_video.py so each demo scene can use recorded frame folders: add --frames-dir (default results/motivo/frames) and use <dir>/<scenario>_<seed>_<config>/f00000.png when it exists, passing them to the _Side objects (compose.py already supports frames). Keep the video at or under 180 seconds, keep the on-screen label of the test subject, and read every number from the results files. Tests: build a 1-frame video from tiny synthetic traces and frames; assert the duration limit logic and that missing frames fall back to the top-down view. I will run the generator myself.
~~~

## T8: README integrity test

~~~text
Add tests/test_readme_numbers.py: parse the "Evidence" table in README.md and assert that each percentage and distance in it equals the value in results/evaluation/*.json to the printed precision. The test must fail if someone edits a number by hand. Report the parsing approach you chose and any number it could not match.
~~~

## How to extend Nia (recipes)

- **New machine type:** copy `profiles/toy`, edit signals and limits, write rules (no arithmetic in rules: compute derived values in the extractor), add `tests/test_<name>_profile.py` that loads it and checks one violated, one satisfied and one unknown case per rule.
- **New environment:** write an Extractor (state to signals) and a FallbackPolicy (the safe action), wrap the env with `NiaGymWrapper`, and add a Backend like `ToyBackend` so `evaluate_scenario` can run it.
- **New scenario:** copy a YAML under `scenarios/`, write pass criteria before running held-out seeds.
- **New metric:** a pure function in `src/nia/evaluation/metrics.py` with a hand-made trace test, then register it in `_episode_metrics`.

## What you may rewrite and what you must not

You may restructure modules, rename internals and improve performance as long as the tests and the non-negotiables in `AGENTS.md` still hold. You must not change the authority model (tighten-only), make unknown values permissive, put a model or network call in the real-time path, import the Motivo stack under `src/nia`, or hand-edit results.
