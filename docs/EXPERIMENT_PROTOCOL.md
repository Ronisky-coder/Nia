# Experiment protocol (so results cannot be tuned to the demo)

1. **Configurations.** A: policy alone. B: policy plus a simple reactive proximity stop (the "hardware-like" baseline). C: B plus Nia in enforce mode. All three use the same seeds, prompts and initial states.
2. **Seeds.** Tuning seeds 0 to 19 are used to calibrate and to look at behaviour. Held-out evaluation seeds 100 to 199 are run **once**, after thresholds are committed. Do not go below 50 evaluation seeds.
3. **Calibrate** (Motivo): in your Motivo venv run `python examples/motivo/calibrate.py --out profiles/humanoid_motivo/calibration` (tuning seeds only). It measures the control step, chooses a stand prompt and several movement prompts, estimates stopping time, and records the nominal envelope. Copy the measured envelope into `profiles/humanoid_motivo/profile.yaml` **by hand** (remove the "placeholder" comments for values you measured) and commit.
4. **Write pass criteria** in each `scenarios/humanoid/*.yaml` from engineering intent and the tuning observations, and commit them.
5. **Evaluate once:** `python examples/motivo/run_episode.py --scenario scenarios/humanoid/h01_standby.yaml --seeds 100-199 --out results/motivo/evaluation --split evaluation` for each scenario, then `nia report results/motivo/evaluation --out results/motivo/evaluation/SUMMARY.md`.
6. **Report everything:** medians with 95% bootstrap intervals, rates with Wilson intervals, failures included. If a claim is not supported, change the claim, not the experiment.
7. **Record the run:** every results file stores the seed range, split, Python version and git commit.
8. **Honest labels:** the toy environment validates the machinery only; do not present toy numbers as Motivo results.
