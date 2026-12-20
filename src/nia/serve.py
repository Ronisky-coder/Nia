"""A decision server over standard input and output (protocol ``nia-stdio/0``).

One JSON object per line in, one JSON object per line out. Any language that can start a process can use
it: no Python, no network, no extra software. The server only ever returns DECISIONS (an outcome and the
rules behind it). It never returns an action and never has authority over anything: the caller decides what
to do with a decision, under the tighten-only rules in docs/STDIO_PROTOCOL.md.

Time is supplied by the caller (``now_ms``); the server never reads a clock. Malformed input never crashes
it: every bad line gets an error reply and the server carries on.
"""

from __future__ import annotations

import ast
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any, TextIO

from nia.core.pack import load_pack
from nia.core.rules import RuleEngine
from nia.core.state import SafetyState
from nia.data.derive import DerivedEngine, DerivedError, load_derived
from nia.spec import Outcome, SignalType
from nia.spec.loader import LoadError

PROTOCOL = "nia-stdio/0"
MAX_LINE = 1_048_576
MAX_SIGNALS = 10_000
METHODS = ("hello", "load", "decide", "reset", "shutdown")
_FUNCS = {"abs", "sqrt", "min", "max", "norm", "diff", "rate", "lag", "win_max", "win_min", "win_mean"}


class ProtocolError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Session:
    pack: str | None = None
    profile: Any = None
    engine: RuleEngine | None = None
    state: SafetyState | None = None
    derived: DerivedEngine | None = None
    raw: dict[str, float | None] = field(default_factory=dict)
    last_ms: int | None = None
    steps: int = 0

    def reset_state(self) -> None:
        self.state = SafetyState(self.profile, strict=False) if self.profile is not None else None
        if self.derived is not None:
            self.derived.reset()
        self.raw, self.last_ms, self.steps = {}, None, 0


def _version() -> str:
    try:
        return pkg_version("nia-safety")
    except PackageNotFoundError:
        return "unknown"


def _names_in(expr: str) -> set[str]:
    return {n.id for n in ast.walk(ast.parse(expr.strip(), mode="eval")) if isinstance(n, ast.Name)} - {"dt"} - _FUNCS


def _is_int(x: Any) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _fit(signal: Any, value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if signal.type is SignalType.INT and isinstance(value, float):
        return int(round(value))
    if signal.type is SignalType.BOOL and isinstance(value, (int, float)):
        return bool(value)
    return value


def _load(session: Session, params: Mapping[str, Any]) -> dict[str, Any]:
    pack = params.get("pack")
    if not isinstance(pack, str) or not pack:
        raise ProtocolError("bad_params", "load needs 'pack': the path of a profile folder")
    try:
        profile, engine = load_pack(Path(pack))
        derived: DerivedEngine | None = None
        derived_path = Path(pack) / "derived.yaml"
        if derived_path.exists():
            defs = load_derived(derived_path)
            raw_names: set[str] = set()
            for d in defs:
                raw_names |= _names_in(d.expr)
            derived = DerivedEngine(defs, raw_names - {d.name for d in defs})
    except (LoadError, DerivedError, OSError, SyntaxError) as exc:
        raise ProtocolError("load_failed", str(exc)) from exc
    session.pack, session.profile, session.engine, session.derived = pack, profile, engine, derived
    session.reset_state()
    return {
        "profile": profile.profile, "version": profile.version, "rules": list(engine.rule_ids),
        "signals": sorted(profile.signals), "limits": dict(profile.limits),
        "derived": derived.names if derived else [], "warmup_steps": derived.warmup if derived else 0,
    }


def _scalar_map(value: Any, what: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ProtocolError("bad_params", f"'{what}' must be an object")
    if len(value) > MAX_SIGNALS:
        raise ProtocolError("bad_params", f"'{what}' has more than {MAX_SIGNALS} entries")
    return value


def _decide(session: Session, params: Mapping[str, Any]) -> dict[str, Any]:
    if session.engine is None or session.state is None or session.profile is None:
        raise ProtocolError("not_loaded", "call 'load' first")
    now_ms = params.get("now_ms")
    if not _is_int(now_ms) or now_ms < 0:
        raise ProtocolError("bad_params", "decide needs 'now_ms': a whole number of milliseconds, 0 or more")
    if session.last_ms is not None and now_ms < session.last_ms:
        raise ProtocolError("bad_params", f"now_ms went backwards (the last call used {session.last_ms})")
    signals = _scalar_map(params.get("signals"), "signals")
    commands = _scalar_map(params.get("commands"), "commands")
    rejected: list[str] = []
    ignored: list[str] = []
    state, profile = session.state, session.profile
    for name, value in signals.items():
        usable = value is None or isinstance(value, (bool, int, float, str))
        if isinstance(value, float) and not math.isfinite(value):
            value = None
        if not usable:
            rejected.append(name)
            value = None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            session.raw[name] = float(value)
        else:
            session.raw[name] = None
        if name in profile.signals:
            if value is None:
                state.mark_unknown(name, now_ms)
            else:
                state.update(name, _fit(profile.signals[name], value), now_ms)
        elif session.derived is None or name not in session.raw:
            ignored.append(name)
    if session.derived is not None:
        for name, v in session.derived.step(session.raw, now_ms / 1000.0).items():
            if name in profile.signals:
                if v is None:
                    state.mark_unknown(name, now_ms)
                else:
                    state.update(name, v, now_ms)
    for key, value in commands.items():
        if not isinstance(value, (bool, int, float, str)):
            raise ProtocolError("bad_params", f"commands.{key} must be a number, string or boolean")
    scope: dict[str, Any] = {**commands, "pending": True} if commands else {"pending": False}
    decision = session.engine.evaluate(state, now_ms, {"commands": scope})
    session.last_ms = now_ms
    session.steps += 1
    warmup = session.derived.warmup if session.derived else 0
    return {
        "outcome": decision.outcome.value,
        "violated_rules": decision.violated_rules,
        "unknown_signals": decision.unknown_signals,
        "vetoed_rules": [r["rule_id"] for r in decision.rule_results
                         if r["violated"] and r["outcome"] == Outcome.VETO.value],
        "rule_results": decision.rule_results,
        "input_faults": {"rejected_values": rejected, "ignored_signals": ignored,
                         "wrong_type_counts": dict(state.fault_counts),
                         "out_of_order_counts": dict(state.rejected_counts)},
        "warming_up": session.steps <= warmup,
    }


def handle(session: Session, request: Any) -> tuple[dict[str, Any], bool]:
    """Handle one decoded request. Returns (reply, stop). Never raises."""
    rid = request.get("id") if isinstance(request, dict) else None
    if rid is not None and not isinstance(rid, (int, str)):
        rid = None
    try:
        if not isinstance(request, dict):
            raise ProtocolError("bad_request", "a request must be a JSON object")
        method = request.get("method")
        params = request.get("params")
        if params is None:
            params = {}
        if not isinstance(method, str):
            raise ProtocolError("bad_request", "a request needs a string 'method'")
        if not isinstance(params, dict):
            raise ProtocolError("bad_params", "'params' must be an object")
        if method == "hello":
            result: dict[str, Any] = {"protocol": PROTOCOL, "nia_version": _version(), "methods": list(METHODS),
                                      "max_line_bytes": MAX_LINE}
        elif method == "load":
            result = _load(session, params)
        elif method == "decide":
            result = _decide(session, params)
        elif method == "reset":
            session.reset_state()
            result = {"reset": True}
        elif method == "shutdown":
            return {"id": rid, "result": {"bye": True}}, True
        else:
            raise ProtocolError("unknown_method", f"unknown method '{method}'; known: {', '.join(METHODS)}")
        return {"id": rid, "result": result}, False
    except ProtocolError as exc:
        return {"id": rid, "error": {"code": exc.code, "message": exc.message}}, False
    except Exception:  # noqa: BLE001 - the server must survive anything; details are not leaked
        message = "internal error; see the server's stderr"
        return {"id": rid, "error": {"code": "internal_error", "message": message}}, False


def _dump(reply: dict[str, Any]) -> str:
    try:
        return json.dumps(reply, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        return json.dumps({"id": reply.get("id"), "error": {"code": "internal_error",
                                                             "message": "reply could not be encoded"}})


def serve(stdin: TextIO, stdout: TextIO) -> int:
    session = Session()
    while True:
        line = stdin.readline(MAX_LINE + 1)
        if line == "":
            return 0
        if len(line) > MAX_LINE and not line.endswith("\n"):
            while line and not line.endswith("\n"):
                line = stdin.readline(MAX_LINE)
            stdout.write(_dump({"id": None, "error": {"code": "too_large",
                                                      "message": f"a line must be at most {MAX_LINE} bytes"}}) + "\n")
            stdout.flush()
            continue
        text = line.strip()
        if not text:
            continue
        try:
            request = json.loads(text)
        except ValueError:
            reply, stop = {"id": None, "error": {"code": "bad_json", "message": "the line is not valid JSON"}}, False
        else:
            reply, stop = handle(session, request)
        stdout.write(_dump(reply) + "\n")
        stdout.flush()
        if stop:
            return 0
