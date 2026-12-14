"""Offline data tools: dictionary, derived signals, readers, shadow replay, calibration, fault injection, CLI."""

from __future__ import annotations

import csv
import json
import math
import random
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from nia.core.pack import load_pack
from nia.data.calibrate import calibrate, limits_snippet, split_of, write_calibration
from nia.data.derive import DerivedDef, DerivedEngine, DerivedError, load_derived
from nia.data.dictionary import DICTIONARY, unit_mismatches, unknown_names
from nia.data.inject import Injection
from nia.data.readers import iter_episodes, load_replay_config
from nia.data.replay import replay, write_report
from nia.runtime.cli import app
from nia.spec.loader import LoadError

ROOT = Path(__file__).resolve().parents[1]
JOINTS = [f"jv{i}" for i in range(7)]


# ---- helpers --------------------------------------------------------------------------------------


def make_pack(tmp: Path, **limits: float) -> Path:
    """Copy the arm template and set chosen limits (everything else stays at the disabled placeholder)."""
    pack = tmp / "pack"
    shutil.copytree(ROOT / "profiles" / "robot_arm", pack)
    text = (pack / "profile.yaml").read_text()
    for name, value in limits.items():
        text = re.sub(rf"(?m)^(\s+{name}:\s*)[0-9.e+]+", rf"\g<1>{value}", text)
    (pack / "profile.yaml").write_text(text)
    return pack


def write_csv(path: Path, episodes: dict[str, list[dict[str, float]]]) -> None:
    cols = ["episode", "t", *JOINTS, "vx", "vy", "vz", "grip", "obs_age"]
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for ep, rows in episodes.items():
            for r in rows:
                w.writerow([ep, r["t"], *[r[j] for j in JOINTS], r["vx"], r["vy"], r["vz"], r["grip"], r["obs_age"]])


def smooth_episode(n: int = 100, hz: float = 15.0, seed: int = 0, amp: float = 0.5) -> list[dict[str, float]]:
    rng = random.Random(seed)
    phase = [rng.uniform(0, 6.28) for _ in JOINTS]
    rows = []
    for k in range(n):
        t = k / hz
        row = {"t": t, "vx": 0.2, "vy": 0.2, "vz": 0.2, "grip": 0.5, "obs_age": 0.0}
        for i, j in enumerate(JOINTS):
            row[j] = amp * math.sin(2 * math.pi * 0.2 * t + phase[i])
        rows.append(row)
    return rows


def replay_config(tmp: Path, data: str = "data.csv", with_age: bool = False) -> Path:
    signals = {j: {"column": j} for j in JOINTS}
    signals |= {"ee_vx": {"column": "vx"}, "ee_vy": {"column": "vy"}, "ee_vz": {"column": "vz"},
                "grip": {"column": "grip"}}
    if with_age:
        signals["obs_age_ms"] = {"column": "obs_age"}
    cfg = {"format": "csv", "files": [data], "episode": "episode", "time": {"column": "t", "unit": "s"},
           "signals": signals}
    path = tmp / "replay.yaml"
    path.write_text(json.dumps(cfg))  # JSON is valid YAML
    return path


LIMITS: dict[str, float] = {
    "typical_ee_speed_mps": 1.0, "hard_ee_speed_mps": 2.0, "typical_joint_vel_max_rps": 1.0,
    "hard_joint_vel_max_rps": 3.0, "typical_joint_acc_max_rps2": 2.0, "hard_joint_acc_max_rps2": 20.0,
    "typical_cmd_jump_max_rps": 1.0, "hard_cmd_jump_max_rps": 3.0, "typical_gripper_rate_per_s": 2.0,
    "hard_gripper_rate_per_s": 8.0,
}


def spiked(n: int = 100, seed: int = 1) -> list[dict[str, float]]:
    rows = smooth_episode(n, seed=seed)
    for k in range(50, 60):
        rows[k]["jv0"] += 5.0
    return rows


# ---- dictionary and derived signals -----------------------------------------------------------------


def test_dictionary_flags_unknown_names_and_unit_mismatches() -> None:
    assert "ee_speed_mps" in DICTIONARY
    assert unknown_names(["ee_speed_mps", "my_custom_signal"]) == ["my_custom_signal"]
    assert unit_mismatches({"ee_speed_mps": "m/s", "tilt_deg": "rad"}) == ["tilt_deg: declared 'rad', dictionary says 'deg'"]


def _eng(*defs: tuple[str, str], raw: tuple[str, ...] = ("a", "b")) -> DerivedEngine:
    return DerivedEngine([DerivedDef(n, e) for n, e in defs], raw)


def test_derived_arithmetic_norm_and_unknown_propagation() -> None:
    e = _eng(("n", "norm(a, b)"), ("s", "a + 2 * b"), ("d", "a / b"))
    out = e.step({"a": 3.0, "b": 4.0}, 0.0)
    assert out == {"n": 5.0, "s": 11.0, "d": 0.75}
    assert e.step({"a": 3.0, "b": 0.0}, 0.1)["d"] is None         # division by zero is unknown, not infinity
    assert e.step({"a": None, "b": 4.0}, 0.2)["n"] is None         # unknown in, unknown out
    assert e.step({"a": float("nan"), "b": 4.0}, 0.3)["s"] is None


def test_diff_rate_and_warmup() -> None:
    e = _eng(("r", "rate(a)"), ("rr", "rate(rate(a))"))
    assert e.warmup == 2
    assert e.step({"a": 0.0}, 0.0) == {"r": None, "rr": None}
    assert e.step({"a": 1.0}, 0.5)["r"] == pytest.approx(2.0)
    third = e.step({"a": 4.0}, 1.0)
    assert third["r"] == pytest.approx(6.0) and third["rr"] == pytest.approx(8.0)
    e.reset()
    assert e.step({"a": 5.0}, 0.0)["r"] is None                     # no state leaks between episodes


def test_windows_and_lag() -> None:
    e = _eng(("m", "win_mean(a, 3)"), ("hi", "win_max(a, 3)"), ("l", "lag(a, 2)"))
    outs = [e.step({"a": float(v)}, i * 0.1) for i, v in enumerate([1, 2, 6, 3])]
    assert outs[1]["m"] is None and outs[2]["m"] == pytest.approx(3.0)
    assert outs[3]["m"] == pytest.approx(11 / 3) and outs[3]["hi"] == 6.0
    assert outs[1]["l"] is None and outs[2]["l"] == 1.0 and outs[3]["l"] == 2.0


@pytest.mark.parametrize("expr,msg", [
    ("c + 1", "unknown signal 'c'"), ("open(a)", "only these functions"), ("a.b", "unsupported syntax"),
    ("a if b else 1", "unsupported syntax"), ("win_max(a, 0)", "whole-number"), ("win_max(a, b)", "whole-number"),
    ("'text'", "only numbers"), ("rate(a, b)", "takes one argument"), ("a ** 2", "unsupported syntax"),
    ("max()", "at least one"), ("a +", "invalid expression"),
])
def test_derived_expression_rejections(expr: str, msg: str) -> None:
    with pytest.raises(DerivedError, match=msg):
        _eng(("x", expr))


def test_derived_name_clash_and_size_limit() -> None:
    with pytest.raises(DerivedError, match="same name"):
        _eng(("a", "b + 1"))
    with pytest.raises(DerivedError, match="too large"):
        _eng(("x", " + ".join(["a"] * 400)))


def test_later_derived_signals_may_use_earlier_ones_and_carry_warmup() -> None:
    e = _eng(("v", "abs(a)"), ("acc", "rate(v)"))
    assert e.warmup == 1 and e.step({"a": -2.0}, 0.0)["acc"] is None
    assert e.step({"a": -4.0}, 1.0)["acc"] == pytest.approx(2.0)


def test_load_derived_from_yaml_and_template_compiles() -> None:
    defs = load_derived(ROOT / "profiles" / "robot_arm" / "derived.yaml")
    raw = [*JOINTS, "ee_vx", "ee_vy", "ee_vz", "grip"]
    eng = DerivedEngine(defs, raw)
    assert eng.warmup == 1 and "joint_acc_max_rps2" in eng.names


# ---- readers ------------------------------------------------------------------------------------


def test_csv_reader_groups_episodes_and_extracts(tmp_path: Path) -> None:
    write_csv(tmp_path / "data.csv", {"a": smooth_episode(20), "b": smooth_episode(30, seed=2)})
    cfg = load_replay_config(replay_config(tmp_path))
    eps = list(iter_episodes(cfg))
    assert [e.id for e in eps] == ["a", "b"] and len(eps[0].times) == 20 and len(eps[1].rows) == 30
    assert eps[0].times[1] == pytest.approx(1 / 15) and eps[0].rows[0]["grip"] == 0.5
    strided = list(iter_episodes(cfg, stride=5))
    assert len(strided[0].times) == 4 and strided[0].times[1] == pytest.approx(5 / 15)
    assert len(list(iter_episodes(cfg, max_episodes=1))) == 1


def test_non_contiguous_episodes_are_counted(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    write_csv(path, {"a": smooth_episode(5), "b": smooth_episode(5)})
    text = path.read_text().splitlines()
    path.write_text("\n".join([*text, text[1]]) + "\n")                # an 'a' row appended after 'b'
    stats: dict[str, int] = {}
    list(iter_episodes(load_replay_config(replay_config(tmp_path)), stats=stats))
    assert stats["non_contiguous"] == 1


def test_jsonl_with_list_columns_index_constants_hz_and_nan(tmp_path: Path) -> None:
    rows = [{"ep": 1, "q": [0.1, 0.2], "x": None}, {"ep": 1, "q": [0.3, 0.4], "x": 1.0}, {"ep": 2, "q": [0.5], "x": 2.0}]
    (tmp_path / "d.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    cfg = {"format": "jsonl", "files": ["d.jsonl"], "episode": "ep", "time": {"hz": 10},
           "signals": {"q1": {"column": "q", "index": 1}, "x": {"column": "x"}, "mode": {"constant": "active"}}}
    (tmp_path / "c.yaml").write_text(json.dumps(cfg))
    eps = list(iter_episodes(load_replay_config(tmp_path / "c.yaml")))
    assert eps[0].times == [0.0, 0.1] and eps[0].rows[0] == {"q1": 0.2, "x": None, "mode": "active"}
    assert eps[1].rows[0]["q1"] is None                              # index beyond the list: unknown


def test_replay_config_errors_are_clear(tmp_path: Path) -> None:
    base: dict[str, Any] = {"format": "csv", "files": ["nothing.csv"], "time": {"hz": 10}, "signals": {"a": {"column": "a"}}}

    def load(cfg: dict[str, Any]) -> None:
        (tmp_path / "c.yaml").write_text(json.dumps(cfg))
        load_replay_config(tmp_path / "c.yaml")

    with pytest.raises(LoadError, match="no files match"):
        load(base)
    (tmp_path / "nothing.csv").write_text("a\n1\n")
    for patch, msg in (({"format": "xls"}, "format must be"), ({"time": {}}, "time"), ({"signals": {}}, "signals"),
                       ({"time": {"hz": 1, "unit": "min"}}, "unit"), ({"signals": {"a": {}}}, "needs a")):
        with pytest.raises(LoadError, match=msg):
            load({**base, **patch})


@pytest.mark.skipif(__import__("importlib").util.find_spec("pyarrow") is None, reason="pyarrow not installed")
def test_parquet_reader_round_trip(tmp_path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pa.table({"episode_index": [0, 0, 1], "timestamp": [0.0, 0.1, 0.0],
                      "action.joint_velocity": [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]]})
    pq.write_table(table, tmp_path / "d.parquet")
    cfg = {"format": "parquet", "files": ["d.parquet"], "episode": "episode_index",
           "time": {"column": "timestamp"}, "signals": {"jv1": {"column": "action.joint_velocity", "index": 1}}}
    (tmp_path / "c.yaml").write_text(json.dumps(cfg))
    eps = list(iter_episodes(load_replay_config(tmp_path / "c.yaml")))
    assert [e.rows[-1]["jv1"] for e in eps] == [0.4, 0.6]


# ---- replay -----------------------------------------------------------------------------------------


def _dataset(tmp: Path, n_nominal: int = 6) -> None:
    eps = {f"n{i}": smooth_episode(100, seed=i) for i in range(n_nominal)}
    eps["spike"] = spiked()
    write_csv(tmp / "data.csv", eps)


def test_replay_flags_only_the_faulty_episode_and_is_honest_about_gaps(tmp_path: Path) -> None:
    _dataset(tmp_path)
    pack = make_pack(tmp_path, **LIMITS)
    report = replay(load_replay_config(replay_config(tmp_path)), pack)
    by = {r.episode: r for r in report.results}
    assert not any(by[f"n{i}"].would_intervene for i in range(6)) and by["spike"].would_intervene
    assert by["spike"].max_outcome == "HOLD" and by["spike"].first_intervention_s is not None
    assert {"RA-JOINT-VEL-MAX-RPS-TYP", "RA-CMD-JUMP-MAX-RPS-HARD"} <= set(by["spike"].rules)
    assert [x["rule"] for x in report.not_checked] == ["RA-OBS-01"]    # no obs_age_ms in this data
    assert report.disabled_rules == [] and report.warmup_steps == 1
    assert by["n0"].steps == 99                                         # one warm-up sample skipped


def test_disabled_placeholder_limits_are_reported(tmp_path: Path) -> None:
    _dataset(tmp_path, 1)
    pack = make_pack(tmp_path, typical_ee_speed_mps=1.0)                # everything else still disabled
    report = replay(load_replay_config(replay_config(tmp_path)), pack)
    disabled = {d["rule"] for d in report.disabled_rules}
    assert "RA-EE-SPEED-MPS-HARD" in disabled and "RA-EE-SPEED-MPS-TYP" not in disabled


def test_replay_stride_and_max_episodes(tmp_path: Path) -> None:
    _dataset(tmp_path)
    pack = make_pack(tmp_path, **LIMITS)
    cfg = load_replay_config(replay_config(tmp_path))
    r = replay(cfg, pack, stride=4, max_episodes=3)
    assert len(r.results) == 3 and r.results[0].steps == 24 and r.stride == 4


def test_rules_needing_missing_signals_are_not_checked_but_present_ones_still_run(tmp_path: Path) -> None:
    _dataset(tmp_path, 1)
    pack = make_pack(tmp_path, **LIMITS)
    cfg = load_replay_config(replay_config(tmp_path, with_age=True))
    assert replay(cfg, pack).not_checked == []                          # now obs_age_ms is mapped


def test_no_checkable_rule_is_an_error(tmp_path: Path) -> None:
    write_csv(tmp_path / "data.csv", {"a": smooth_episode(10)})
    (tmp_path / "c.yaml").write_text(json.dumps({"format": "csv", "files": ["data.csv"], "episode": "episode",
                                                 "time": {"column": "t"}, "signals": {"other": {"column": "vx"}}}))
    with pytest.raises(LoadError, match="no rule can be checked"):
        replay(load_replay_config(tmp_path / "c.yaml"), make_pack(tmp_path, **LIMITS))


def test_data_without_a_gripper_still_runs_everything_else(tmp_path: Path) -> None:
    _dataset(tmp_path, 2)
    cfg = json.loads(replay_config(tmp_path).read_text())
    del cfg["signals"]["grip"]
    path = tmp_path / "nogrip.yaml"
    path.write_text(json.dumps(cfg))
    report = replay(load_replay_config(path), make_pack(tmp_path, **LIMITS))
    assert [d["signal"] for d in report.not_derived] == ["gripper_rate_per_s"]
    assert {x["rule"] for x in report.not_checked} == {"RA-OBS-01", "RA-GRIPPER-RATE-PER-S-TYP", "RA-GRIPPER-RATE-PER-S-HARD"}
    assert any(r.would_intervene for r in report.results)                 # the spike episode is still caught


def test_report_files(tmp_path: Path) -> None:
    _dataset(tmp_path, 2)
    pack = make_pack(tmp_path, **LIMITS)
    paths = write_report(replay(load_replay_config(replay_config(tmp_path)), pack), tmp_path / "out")
    rows = list(csv.DictReader(paths[0].open()))
    assert {"episode", "max_outcome", "would_intervene", "intervened_fraction"} <= set(rows[0])
    assert any(c.startswith("n_RA-") for c in rows[0]) and len(rows) == 3
    summary = json.loads(paths[1].read_text())
    assert summary["episodes_would_intervene"] == 1 and "not a safety assessment" in summary["caveat"].lower()


# ---- fault injection --------------------------------------------------------------------------------


def test_injected_spikes_are_detected_and_clean_data_is_not_flagged(tmp_path: Path) -> None:
    write_csv(tmp_path / "data.csv", {f"e{i}": smooth_episode(100, seed=i) for i in range(12)})
    pack = make_pack(tmp_path, **LIMITS)
    cfg = load_replay_config(replay_config(tmp_path))
    r = replay(cfg, pack, injection=Injection("spike", "jv0", 3.0, 10, seed=1))
    inj = r.injection
    assert inj and inj["eligible"] == 12 and inj["detected"] == 12 and inj["already_flagged"] == 0
    assert inj["detection_rate"] == 1.0 and inj["detection_ci95"][0] > 0.7
    assert not any(x.would_intervene for x in r.results)               # the clean copies stay quiet


def test_freeze_injection_needs_a_stale_age_signal_and_is_deterministic(tmp_path: Path) -> None:
    write_csv(tmp_path / "data.csv", {f"e{i}": smooth_episode(100, seed=i) for i in range(8)})
    pack = make_pack(tmp_path, **LIMITS)
    cfg = load_replay_config(replay_config(tmp_path, with_age=True))
    a = replay(cfg, pack, injection=Injection("freeze", None, 1.0, 20, seed=3)).injection
    b = replay(cfg, pack, injection=Injection("freeze", None, 1.0, 20, seed=3)).injection
    assert a == b and a is not None and a["detected"] == 8              # 20 frozen samples at 15 Hz exceed 250 ms
    short = replay(cfg, pack, injection=Injection("freeze", None, 1.0, 2, seed=3)).injection
    assert short is not None and short["missed"] == 8                   # 2 samples (133 ms) stay under the limit


def test_short_episodes_are_skipped_and_counted(tmp_path: Path) -> None:
    write_csv(tmp_path / "data.csv", {"tiny": smooth_episode(8)})
    pack = make_pack(tmp_path, **LIMITS)
    inj = replay(load_replay_config(replay_config(tmp_path)), pack,
                 injection=Injection("spike", "jv0", 3.0, 10)).injection
    assert inj is not None and inj["too_short"] == 1 and inj["eligible"] == 0 and inj["detection_rate"] is None


def test_injection_validation() -> None:
    for bad in (Injection("explode"), Injection("spike"), Injection("spike", "jv0", 0.0), Injection("freeze", None, 1.0, 0)):
        with pytest.raises(ValueError):
            bad.validate()


# ---- calibration ------------------------------------------------------------------------------------


def _noise_dataset(tmp: Path, episodes: int = 200, steps: int = 60) -> None:
    rng = random.Random(7)
    eps = {}
    for e in range(episodes):
        rows = smooth_episode(steps, seed=e)
        for r in rows:
            r["jv0"] = rng.uniform(-1.0, 1.0)
        eps[f"e{e:03d}"] = rows
    write_csv(tmp / "data.csv", eps)


def test_split_is_stable_disjoint_and_roughly_proportional() -> None:
    ids = [f"ep{i}" for i in range(2000)]
    first = [split_of(i, 0, 0.5) for i in ids]
    assert first == [split_of(i, 0, 0.5) for i in reversed(ids)][::-1]
    assert 0.45 < first.count("calibration") / len(ids) < 0.55
    assert first != [split_of(i, 1, 0.5) for i in ids]                  # a different seed splits differently


def test_calibration_measures_known_percentiles_and_checks_them_on_held_out_episodes(tmp_path: Path) -> None:
    _noise_dataset(tmp_path)
    cfg = load_replay_config(replay_config(tmp_path))
    res = calibrate(cfg, ["jv0"], percentiles=(95.0, 99.0), ratio=0.5, seed=0)
    assert res["kind"] == "measured" and res["split"]["calibration_episodes"] + res["split"]["evaluation_episodes"] == 200
    thr = res["signals"]["jv0"]["thresholds_per_sample"]
    assert thr["99.0"] == pytest.approx(0.98, abs=0.03) and thr["95.0"] == pytest.approx(0.90, abs=0.04)
    ev = res["signals"]["jv0"]["evaluation"]
    assert ev["steps"] > 4000 and ev["step_exceedance"]["99.0"] < 0.03   # held-out data agrees: about 1%
    assert 0.0 < ev["episode_exceedance"]["99.0"] <= 1.0
    assert calibrate(cfg, ["jv0"], percentiles=(95.0, 99.0), ratio=0.5, seed=0) == res   # reproducible


def test_calibration_of_derived_signals_and_outputs(tmp_path: Path) -> None:
    _noise_dataset(tmp_path, episodes=40)
    pack = make_pack(tmp_path, **LIMITS)
    cfg = load_replay_config(replay_config(tmp_path))
    res = calibrate(cfg, ["joint_vel_max_rps", "cmd_jump_max_rps"], pack_dir=pack, percentiles=(99.0,))
    assert res["warmup_steps"] == 1 and res["signals"]["joint_vel_max_rps"]["samples_seen"] > 0
    files = write_calibration(res, tmp_path / "cal", "99.0")
    snippet = files[1].read_text()
    assert "MEASURED" in snippet and "typical_joint_vel_max_rps:" in snippet and "not a hard safety limit" in snippet
    assert "recorded robot under the recorded conditions" in limits_snippet(res)
    assert json.loads(files[0].read_text())["caveat"].startswith("Measured on the recorded robot")


def test_calibration_rejects_unknown_signals(tmp_path: Path) -> None:
    _noise_dataset(tmp_path, episodes=4)
    with pytest.raises(LoadError, match="not in the data"):
        calibrate(load_replay_config(replay_config(tmp_path)), ["nope"])


# ---- template profile and command line ------------------------------------------------------------------


def test_arm_template_loads_and_starts_fully_disabled() -> None:
    profile, engine = load_pack(ROOT / "profiles" / "robot_arm")
    assert len(engine.rule_ids) == 11
    assert all(v >= 1e5 for k, v in profile.limits.items() if k.startswith(("typical_", "hard_")))


def test_cli_replay_and_calibrate(tmp_path: Path) -> None:
    _dataset(tmp_path)
    pack = make_pack(tmp_path, **LIMITS)
    cfg = replay_config(tmp_path)
    r = CliRunner().invoke(app, ["replay", str(cfg), "--pack", str(pack), "--out", str(tmp_path / "o"),
                                 "--inject", "spike", "--inject-signal", "jv1"])
    assert r.exit_code == 0, r.stdout
    assert "7 episodes replayed" in r.stdout and "NOT CHECKED RA-OBS-01" in r.stdout and "injection 'spike'" in r.stdout
    assert (tmp_path / "o" / "episodes.csv").exists()
    c = CliRunner().invoke(app, ["calibrate", str(cfg), "--signals", "joint_vel_max_rps", "--pack", str(pack),
                                 "--out", str(tmp_path / "c")])
    assert c.exit_code == 0, c.stdout
    assert "calibration episodes" in c.stdout and (tmp_path / "c" / "limits_measured.yaml").exists()


def test_cli_errors_are_clear(tmp_path: Path) -> None:
    r = CliRunner().invoke(app, ["replay", str(tmp_path / "missing.yaml"), "--pack", str(tmp_path)])
    assert r.exit_code == 2 and "error:" in (r.stdout + r.stderr)
    _dataset(tmp_path, 1)
    bad = CliRunner().invoke(app, ["replay", str(replay_config(tmp_path)), "--pack", str(make_pack(tmp_path, **LIMITS)),
                                   "--inject", "explode"])
    assert bad.exit_code == 2 and "injection kind" in (bad.stdout + bad.stderr)
