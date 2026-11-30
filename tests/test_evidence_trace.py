"""Evidence hash chain, signing, tamper detection, sampling sink, and trace round-trip."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nia.core.evidence import EvidenceWriter, generate_keypair, make_sink, read_records, verify_log
from nia.evaluation.trace import TraceError, TraceWriter, read_trace


@pytest.fixture()
def keys(tmp_path: Path) -> tuple[Path, Path]:
    priv, pub = tmp_path / "k.priv", tmp_path / "k.pub"
    generate_keypair(priv, pub)
    return priv, pub


def _make_log(tmp_path: Path, priv: Path, n: int = 12) -> Path:
    path = tmp_path / "log.jsonl"
    with EvidenceWriter(path, signing_key=priv, checkpoint_every=5) as w:
        for i in range(n):
            w.record(i * 50, "step", {"step": i, "outcome": "HOLD" if i % 3 == 0 else "ALLOW"})
    return path


def _rewrite(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_valid_log_verifies(tmp_path: Path, keys: tuple[Path, Path]) -> None:
    path = _make_log(tmp_path, keys[0])
    result = verify_log(path, keys[1])
    assert result.ok and result.first_bad_seq is None


def test_edited_record_detected_with_seq(tmp_path: Path, keys: tuple[Path, Path]) -> None:
    path = _make_log(tmp_path, keys[0])
    lines = path.read_text().splitlines()
    rec = json.loads(lines[4])
    rec["body"]["outcome"] = "ALLOW"
    lines[4] = json.dumps(rec, sort_keys=True, separators=(",", ":"))
    _rewrite(path, lines)
    result = verify_log(path, keys[1])
    assert not result.ok and result.first_bad_seq == 4


def test_deleted_record_detected(tmp_path: Path, keys: tuple[Path, Path]) -> None:
    path = _make_log(tmp_path, keys[0])
    lines = path.read_text().splitlines()
    del lines[3]
    _rewrite(path, lines)
    result = verify_log(path, keys[1])
    assert not result.ok and result.first_bad_seq == 3


def test_reordered_records_detected(tmp_path: Path, keys: tuple[Path, Path]) -> None:
    path = _make_log(tmp_path, keys[0])
    lines = path.read_text().splitlines()
    lines[2], lines[3] = lines[3], lines[2]
    _rewrite(path, lines)
    assert not verify_log(path, keys[1]).ok


def test_truncated_tail_detected(tmp_path: Path, keys: tuple[Path, Path]) -> None:
    path = _make_log(tmp_path, keys[0])
    lines = path.read_text().splitlines()
    _rewrite(path, lines[:-2])
    result = verify_log(path, keys[1])
    assert not result.ok and "truncated" in result.reason


def test_wrong_key_fails_signature(tmp_path: Path, keys: tuple[Path, Path]) -> None:
    path = _make_log(tmp_path, keys[0])
    other_priv, other_pub = tmp_path / "o.priv", tmp_path / "o.pub"
    generate_keypair(other_priv, other_pub)
    result = verify_log(path, other_pub)
    assert not result.ok and "signature" in result.reason


def test_rechained_forgery_fails_signature(tmp_path: Path, keys: tuple[Path, Path]) -> None:
    """An attacker who recomputes the whole hash chain still cannot forge checkpoint signatures."""
    path = _make_log(tmp_path, keys[0])
    forged = tmp_path / "forged.jsonl"
    other_priv, _ = tmp_path / "o.priv", tmp_path / "o.pub"
    generate_keypair(other_priv, tmp_path / "o.pub")
    with EvidenceWriter(forged, signing_key=other_priv, checkpoint_every=5) as w:
        for rec in read_records(path)[1:-1]:
            if rec["type"] != "checkpoint":
                w.record(rec["t_ms"], rec["type"], rec["body"])
    assert verify_log(forged).ok  # self-consistent chain...
    assert not verify_log(forged, keys[1]).ok  # ...but not signed by the real key


def test_sink_keeps_non_allow_changes_and_snapshots(tmp_path: Path, keys: tuple[Path, Path]) -> None:
    path = tmp_path / "s.jsonl"
    with EvidenceWriter(path, signing_key=keys[0]) as w:
        sink = make_sink(w, snapshot_every=10)
        outcomes = ["ALLOW"] * 5 + ["HOLD"] * 3 + ["ALLOW"] * 25
        for i, o in enumerate(outcomes):
            sink({"type": "step", "step": i, "t_ms": i * 50, "outcome": o})
        sink({"type": "command", "t_ms": 99, "accepted": False})
    recs = read_records(path)
    steps = [r["body"]["step"] for r in recs if r["type"] == "step"]
    assert {5, 6, 7, 8}.issubset(steps)           # the HOLD block and the change back
    assert 0 in steps and 10 in steps and 20 in steps  # snapshots
    assert 3 not in steps                           # quiet ALLOW steps are dropped
    assert any(r["type"] == "command" for r in recs)
    assert verify_log(path, keys[1]).ok


def test_trace_round_trip_and_validation(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    w = TraceWriter(path, {"scenario": "H-01", "seed": 3, "config": "C", "dt": 0.05})
    w.step({"step": 0, "t": 0.0, "signals": {"x": 1.0}, "decision": {"outcome": "ALLOW"}})
    w.close()
    header, steps = read_trace(path)
    assert header["scenario"] == "H-01" and steps[0]["signals"] == {"x": 1.0}
    path.write_text('{"v": 99, "scenario": "x", "seed": 1, "config": "A", "dt": 0.05}\n')
    with pytest.raises(TraceError, match="version"):
        read_trace(path)
    with pytest.raises(TraceError, match="missing"):
        TraceWriter(tmp_path / "u.jsonl", {"scenario": "x"})
