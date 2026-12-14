# Offline replay, calibration and fault injection

Three commands that work on recorded data, with no robot and no network:

| Command | Question it answers |
|---|---|
| `nia replay` | "What would Nia have flagged in these recordings?" (shadow mode: nothing is enforced) |
| `nia calibrate` | "What is a typical envelope for this robot's speeds, accelerations and command changes?" (measured on one set of episodes, checked on another) |
| `nia replay --inject ...` | "If a fault happened in these trajectories, would the rules notice?" (detection rate with an interval) |

Try everything on synthetic data first: `python scripts/try_replay.py`.

## 1. Describe your data in a replay config

```yaml
format: parquet                  # csv | jsonl | parquet (parquet needs: pip install pyarrow)
files: ["data/**/*.parquet"]     # patterns, relative to this file
episode: episode_index           # column that identifies the episode
time: {column: timestamp, unit: s}   # or {hz: 15} if rows carry no timestamp
signals:
  jv0: {column: action.joint_velocity, index: 0}   # element of a list-valued column
  grip: {column: action.gripper_position, index: 0}
  mode: {constant: active}
```
Rows of one episode must be contiguous (non-contiguous episodes are counted and reported). `profiles/robot_arm/replay.example.yaml` is a starting point for LeRobotDataset-v3-style tables; **check the column names against your tables**.

## 2. Pick or write a profile pack

A pack is a folder with `profile.yaml`, `rules.yaml` and, optionally, `derived.yaml`. `profiles/robot_arm/` is a template with two tiers per metric: a **typical** envelope (alerts, measured from data) inside a **hard** limit (holds, from the manufacturer or design). Both tiers start at a disabled placeholder (1,000,000); replay lists disabled rules so nothing is implied before you set a value.

### Derived signals (`derived.yaml`)

Rules have no arithmetic. Derived signals are small formulas over your raw signals:

```yaml
derived:
  joint_acc_max_rps2:
    expr: "max(abs(rate(jv0)), abs(rate(jv1)))"
    unit: rad/s^2
```
Allowed: numbers, signal names (raw or defined earlier), `dt`, `+ - * /`, unary minus, and `abs sqrt min max norm diff rate lag win_max win_min win_mean`. Anything else is rejected. A missing input gives an unknown output, never a silent zero. The first samples of each episode are skipped until every formula has the history it needs (`warmup`, reported). Units are not checked.

## 3. What honest looks like in the output

- **NOT CHECKED:** a rule needs a signal your data does not have (for example `obs_age_ms`, or a person-distance sensor). It is listed, not evaluated.
- **NOT DERIVED:** a formula needs inputs your data lacks (for example no gripper column). It is listed, and rules depending on it become NOT CHECKED.
- **DISABLED:** the limit is still the placeholder, so the rule cannot fire.
- Outputs: `episodes.csv` (one row per episode: steps, duration, worst outcome, `would_intervene`, fraction of steps intervened, first intervention time, per-rule counts `n_<RULE>`) and `summary.json`. Join `episodes.csv` to an index table on `episode`.

## 4. Calibrate

```powershell
nia calibrate replay.yaml --signals ee_speed_mps,joint_vel_max_rps,joint_acc_max_rps2,cmd_jump_max_rps --pack profiles/robot_arm --out results/calibration
```
Episodes are split by a stable hash of their id (default 50/50, seed 0). Percentiles are measured on the calibration half (a uniform random sample of up to 200,000 values per signal); the evaluation half is then streamed past those thresholds to confirm they generalise (about 1% of steps should exceed a p99 threshold). Output: `calibration.json` (labelled `measured`, with a dataset fingerprint and the split) and `limits_measured.yaml` (lines to paste into the profile as `typical_*`). **Review them and paste by hand.** Dataset-derived numbers describe the recorded robot under the recorded conditions; they are never hard limits and never general limits.

## 5. Measure detection with injected faults

```powershell
nia replay replay.yaml --pack profiles/robot_arm --inject spike --inject-signal jv1 --inject-factor 3 --inject-steps 10
```
Each episode is replayed twice: clean, and with a fault injected at a deterministic random point (`spike`: a large offset; `reversal`: sign flip; `freeze`: stale data, which needs an `obs_age_ms` signal). A fault counts as **detected** when a rule fires on the injected copy and not on the clean copy in the same window; episodes already flagged on clean data are reported separately, and the rate comes with a 95% Wilson interval. This measures the rules, not real-world hazards: real logs have no unsafe labels.

## 6. Plan for a real dataset (for example teleoperated arm episodes)

1. Map columns; run on 100 episodes with `--max-episodes 100` to check the mapping.
2. `nia calibrate` on the full set; paste the measured typical envelope; set the hard limits from the manufacturer's documentation (never from the data).
3. Commit the config, profile and thresholds **before** the final run (pre-registration).
4. Full `nia replay`; join `episodes.csv` to the dataset index.
5. Injection runs for each fault type; report detection with intervals.
6. Publish as **annotations with their limits** (one arm type, human-controlled, not a safety guarantee).

## 7. Performance and limits

- Measured here on a laptop-class CPU: about 95,000 rows per second to read and map a CSV; about 6,000 steps per second to replay the 11-rule arm template with derived signals. For about 25 million samples that is roughly 1 to 2 hours on one core (an estimate: Parquet reading speed and your episode lengths will change it). `--stride N` uses every Nth row; you can also run several processes over different file patterns.
- Parquet reading needs `pyarrow` and **has not been tested against real LeRobot or DROID files**; it is tested only with a small synthetic table.
- The rule engine is the Python reference; a compiled core is on the roadmap.
- Nothing here is a safety assessment or certification.
