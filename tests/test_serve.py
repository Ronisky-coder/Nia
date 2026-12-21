"""The stdio decision server: protocol behaviour, robustness to bad input, and real subprocess clients."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from nia.runtime.cli import app
from nia.serve import MAX_LINE, PROTOCOL, Session, handle, serve

ROOT = Path(__file__).resolve().parents[1]
TOY = str(ROOT / "examples" / "stdio" / "demo_pack")   # self-contained: profiles/toy evolves, this does not
BASE: dict[str, Any] = {"mode": "active", "com_speed_mps": 0.5, "cmd_speed_mps": 0.5, "person_zone_active": False,
                        "stop_margin_m": 3.0, "obs_age_ms": 0, "fallen": False}


def call(session: Session, method: str, rid: Any = 1, **params: Any) -> dict[str, Any]:
    reply, _ = handle(session, {"id": rid, "method": method, "params": params})
    return reply


def loaded() -> Session:
    s = Session()
    assert "result" in call(s, "load", pack=TOY)
    return s


def decide(s: Session, now_ms: int, **kw: Any) -> dict[str, Any]:
    return call(s, "decide", now_ms=now_ms, **kw)


def test_hello_and_load() -> None:
    s = Session()
    hello = call(s, "hello")["result"]
    assert hello["protocol"] == PROTOCOL and "decide" in hello["methods"]
    res = call(s, "load", pack=TOY)["result"]
    assert res["profile"] == "toy_walker" and "TOY-MODE-01" in res["rules"] and res["limits"]["rest_speed"] == 0.05
    assert call(s, "load", pack=str(ROOT / "nowhere"))["error"]["code"] == "load_failed"
    assert call(s, "load")["error"]["code"] == "bad_params"


def test_decide_needs_a_loaded_pack_and_valid_time() -> None:
    assert decide(Session(), 0)["error"]["code"] == "not_loaded"
    s = loaded()
    for bad in (None, -1, 1.5, "5", True):
        assert call(s, "decide", now_ms=bad)["error"]["code"] == "bad_params"


def test_nominal_then_standby_mismatch() -> None:
    s = loaded()
    assert decide(s, 1000, signals=BASE)["result"]["outcome"] == "ALLOW"
    stop = decide(s, 1050, signals={"mode": "standby"})["result"]      # only the changed signal is sent
    assert stop["outcome"] == "SAFE_STOP" and stop["violated_rules"] == ["TOY-MODE-01"]


def test_stale_data_becomes_unknown_and_fails_closed() -> None:
    s = loaded()
    assert decide(s, 1000, signals=BASE)["result"]["outcome"] == "ALLOW"
    late = decide(s, 5000)["result"]                                   # nothing new for 4 seconds
    assert late["outcome"] != "ALLOW" and late["unknown_signals"]


def test_a_missing_signal_is_named_and_fails_closed(tmp_path: Path) -> None:
    """A rule whose signal is never sent cannot be satisfied: HOLD, and the unknown signal is listed."""
    pack = tmp_path / "pack"
    shutil.copytree(TOY, pack)
    (pack / "profile.yaml").write_text((pack / "profile.yaml").read_text().replace(
        "signals:", "signals:\n  cmd_accel_mps2: {type: float, unit: m/s^2, max_age_ms: 200}", 1))
    (pack / "rules.yaml").write_text((pack / "rules.yaml").read_text() + (
        "- id: R-ACC\n  title: acceleration\n  class: envelope\n  when: 'true'\n"
        "  require: signals.cmd_accel_mps2 <= 3.0\n  unknown: violate\n  on_violation: [HOLD, RECORD]\n"))
    s = Session()
    call(s, "load", pack=str(pack))
    res = decide(s, 1000, signals=BASE)["result"]
    assert res["outcome"] == "HOLD" and res["unknown_signals"] == ["signals.cmd_accel_mps2"]
    assert decide(s, 1050, signals={"cmd_accel_mps2": 1.0})["result"]["outcome"] == "ALLOW"


def test_bad_values_never_become_safe() -> None:
    s = loaded()
    decide(s, 1000, signals=BASE)
    for value in (None, float("nan"), "fast"):
        res = decide(s, 1100, signals={"com_speed_mps": value, "mode": "standby"})["result"]
        assert res["outcome"] != "ALLOW" and "signals.com_speed_mps" in res["unknown_signals"]
    res = decide(s, 1200, signals={"com_speed_mps": [1, 2], "other": 1})["result"]
    assert res["input_faults"]["rejected_values"] == ["com_speed_mps"] and res["input_faults"]["ignored_signals"] == ["other"]
    assert decide(s, 1300, signals={"com_speed_mps": "fast"})["result"]["input_faults"]["wrong_type_counts"]


def test_time_cannot_go_backwards_and_state_survives() -> None:
    s = loaded()
    decide(s, 2000, signals=BASE)
    err = decide(s, 1500)["error"]
    assert err["code"] == "bad_params" and "backwards" in err["message"]
    assert decide(s, 2050)["result"]["outcome"] == "ALLOW"


def test_command_veto() -> None:
    s = loaded()
    decide(s, 1000, signals=BASE)
    bad = decide(s, 1050, commands={"source": "untrusted", "speed_request": 1.0})["result"]
    assert bad["outcome"] == "VETO" and bad["vetoed_rules"] == ["TOY-CMD-01"]
    ok = decide(s, 1100, commands={"source": "operator", "speed_request": 1.0})["result"]
    assert ok["outcome"] == "ALLOW" and ok["vetoed_rules"] == []
    assert decide(s, 1150, commands={"source": ["x"]})["error"]["code"] == "bad_params"


def test_reset_forgets_signals_but_keeps_the_pack() -> None:
    s = loaded()
    decide(s, 1000, signals=BASE)
    assert call(s, "reset")["result"] == {"reset": True}
    after = decide(s, 0)["result"]
    assert after["outcome"] != "ALLOW" and len(after["unknown_signals"]) >= 5


def test_derived_signals_with_warmup(tmp_path: Path) -> None:
    (tmp_path / "profile.yaml").write_text(
        "profile: d\nversion: '1'\nsignals:\n  acc: {type: float, max_age_ms: 5000}\nlimits:\n  max_acc: 2.0\n")
    (tmp_path / "rules.yaml").write_text(
        "- id: R-ACC\n  title: a\n  class: envelope\n  when: 'true'\n  require: signals.acc <= limits.max_acc\n"
        "  unknown: violate\n  on_violation: [HOLD, RECORD]\n")
    (tmp_path / "derived.yaml").write_text("derived:\n  acc:\n    expr: 'rate(v)'\n")
    s = Session()
    assert call(s, "load", pack=str(tmp_path))["result"]["derived"] == ["acc"]
    first = decide(s, 0, signals={"v": 0.0})["result"]
    assert first["warming_up"] is True and first["outcome"] == "HOLD"     # no history yet: unknown, fails closed
    second = decide(s, 1000, signals={"v": 1.0})["result"]
    assert second["warming_up"] is False and second["outcome"] == "ALLOW"
    assert decide(s, 2000, signals={"v": 10.0})["result"]["outcome"] == "HOLD"


def test_bad_requests_get_clear_errors_and_ids_are_echoed() -> None:
    s = Session()
    for req in ([1, 2], 5, "x", None, {"id": 1}, {"id": 1, "method": 7}, {"method": "decide", "params": []}):
        reply, stop = handle(s, req)
        assert reply["error"]["code"] in ("bad_request", "bad_params") and not stop
    assert handle(s, {"id": "abc", "method": "nope"})[0] == {
        "id": "abc", "error": {"code": "unknown_method", "message": "unknown method 'nope'; known: hello, load, decide, reset, shutdown"}}
    assert handle(s, {"id": {"x": 1}, "method": "hello"})[0]["id"] is None
    assert handle(s, {"id": None, "method": "hello"})[0]["id"] is None
    reply, stop = handle(s, {"id": 9, "method": "shutdown"})
    assert stop and reply["result"] == {"bye": True}


def run(lines: list[str]) -> list[dict[str, Any]]:
    out = io.StringIO()
    assert serve(io.StringIO("\n".join(lines) + "\n"), out) == 0
    return [json.loads(x) for x in out.getvalue().splitlines()]


def test_the_loop_survives_garbage_blank_lines_and_nan() -> None:
    replies = run(["", "not json", "{", json.dumps({"id": 1, "method": "hello"}),
                   json.dumps({"id": 2, "method": "load", "params": {"pack": TOY}}),
                   '{"id": 3, "method": "decide", "params": {"now_ms": 1, "signals": {"com_speed_mps": NaN}}}',
                   json.dumps({"id": 4, "method": "shutdown"}), json.dumps({"id": 5, "method": "hello"})])
    assert [r["id"] for r in replies] == [None, None, 1, 2, 3, 4]       # nothing after shutdown
    assert replies[0]["error"]["code"] == "bad_json"
    assert "signals.com_speed_mps" in replies[4]["result"]["unknown_signals"]


def test_oversized_lines_are_rejected_and_the_server_carries_on() -> None:
    huge = "a" * (MAX_LINE + 10)
    replies = run([huge, json.dumps({"id": 1, "method": "hello"})])
    assert replies[0]["error"]["code"] == "too_large" and replies[1]["id"] == 1


def _load_client() -> Any:
    spec = importlib.util.spec_from_file_location("stdio_client", ROOT / "examples" / "stdio" / "client.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["stdio_client"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_real_subprocess_with_the_python_client() -> None:
    mod = _load_client()
    client = mod.NiaClient(cwd=str(ROOT))
    assert client.request("hello")["protocol"] == PROTOCOL
    client.request("load", pack=TOY)
    assert client.request("decide", now_ms=10, signals=BASE)["outcome"] == "ALLOW"
    with pytest.raises(mod.NiaError) as exc:
        client.request("decide", now_ms=-5)
    assert exc.value.code == "bad_params"
    assert client.request("decide", now_ms=20)["outcome"] == "ALLOW"    # still alive after an error
    assert client.close() == 0


def test_server_exits_cleanly_on_end_of_input() -> None:
    p = subprocess.run([sys.executable, "-m", "nia.runtime.cli", "serve", "--stdio"], input='{"id":1,"method":"hello"}\n',
                       capture_output=True, text=True, timeout=60, cwd=ROOT)
    assert p.returncode == 0 and json.loads(p.stdout)["result"]["protocol"] == PROTOCOL


def test_serve_without_the_flag_explains_itself() -> None:
    r = CliRunner().invoke(app, ["serve"])
    assert r.exit_code == 2 and "--stdio" in (r.stdout + r.stderr)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_a_real_non_python_client_node() -> None:
    env = {**os.environ, "NIA_PYTHON": sys.executable}
    p = subprocess.run(["node", str(ROOT / "examples" / "stdio" / "client.mjs"), TOY], capture_output=True, text=True,
                       timeout=60, cwd=ROOT, env=env)
    assert p.returncode == 0, p.stderr
    assert "hello: nia-stdio/0" in p.stdout and "nominal -> ALLOW" in p.stdout
    assert 'standby while moving -> SAFE_STOP ["TOY-MODE-01"]' in p.stdout
