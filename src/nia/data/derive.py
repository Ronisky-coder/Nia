"""Derived signals: a small, bounded formula layer, declared next to a profile in ``derived.yaml``.

Rules have no arithmetic by design. Speeds, accelerations, jerk and rate of change are computed here
instead, so offline replay and live enforcement compute exactly the same numbers and the formulas are
auditable data, not hidden code.

Language: numbers, signal names (raw or earlier derived), ``dt`` (seconds since the previous sample),
``+ - * /``, unary minus, and the functions ``abs sqrt min max norm diff rate lag win_max win_min win_mean``.
No loops, no other calls, no attributes. Missing values (None, NaN) propagate: an unknown input gives an
unknown output, never a silent zero.
"""

from __future__ import annotations

import ast
import math
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nia.spec.loader import LoadError, _read

MAX_NODES = 300
MAX_DEPTH = 25
MAX_WINDOW = 1000
_FUNCS = {"abs", "sqrt", "min", "max", "norm", "diff", "rate", "lag", "win_max", "win_min", "win_mean"}
_WINDOWED = {"win_max", "win_min", "win_mean"}


class DerivedError(ValueError):
    """A derived-signal definition is invalid; the message names the signal."""


@dataclass(frozen=True)
class DerivedDef:
    name: str
    expr: str
    unit: str | None = None


def load_derived(path: str | Path) -> list[DerivedDef]:
    path = Path(path)
    data = _read(path)
    if isinstance(data, dict) and "derived" in data:
        data = data["derived"]
    if not isinstance(data, dict):
        raise LoadError(f"{path}: expected a mapping of derived signals under 'derived'")
    out = []
    for name, spec in data.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("expr"), str):
            raise LoadError(f"{path}: derived signal '{name}' needs an 'expr' string")
        out.append(DerivedDef(str(name), spec["expr"], spec.get("unit")))
    return out


def _num(x: Any) -> float | None:
    if x is None or isinstance(x, bool):
        return None if x is None else float(x)
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else v


def usable_defs(defs: Iterable[DerivedDef], raw_names: Iterable[str]) -> tuple[list[DerivedDef], list[dict[str, str]]]:
    """Split definitions into those the data can support and those missing inputs (reported, not guessed).

    A definition with a syntax error is kept so that compiling it raises a clear error."""
    known = set(raw_names)
    kept: list[DerivedDef] = []
    skipped: list[dict[str, str]] = []
    for d in defs:
        try:
            tree = ast.parse(d.expr.strip(), mode="eval")
        except SyntaxError:
            kept.append(d)
            continue
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} - {"dt"} - _FUNCS
        missing = sorted(used - known)
        if missing:
            skipped.append({"signal": d.name, "reason": "needs signals not in the data: " + ", ".join(missing)})
            continue
        kept.append(d)
        known.add(d.name)
    return kept, skipped


class _Compiled:
    def __init__(self, definition: DerivedDef, known: set[str], warmups: Mapping[str, int]) -> None:
        self.definition = definition
        try:
            tree = ast.parse(definition.expr.strip(), mode="eval")
        except SyntaxError as exc:
            raise DerivedError(f"derived '{definition.name}': invalid expression: {exc.msg}") from exc
        self.root = tree.body
        self.count = 0
        self.warmup = self._check(self.root, definition.name, known, warmups, 0)

    def _check(self, node: ast.AST, name: str, known: set[str], warmups: Mapping[str, int], depth: int) -> int:
        self.count += 1
        if self.count > MAX_NODES or depth > MAX_DEPTH:
            raise DerivedError(f"derived '{name}': expression is too large or too deeply nested")

        def sub(child: ast.AST) -> int:
            return self._check(child, name, known, warmups, depth + 1)

        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise DerivedError(f"derived '{name}': only numbers are allowed as constants")
            return 0
        if isinstance(node, ast.Name):
            if node.id == "dt":
                return 0
            if node.id not in known:
                raise DerivedError(f"derived '{name}': unknown signal '{node.id}'")
            return warmups.get(node.id, 0)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return sub(node.operand)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            return max(sub(node.left), sub(node.right))
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS or node.keywords:
                raise DerivedError(f"derived '{name}': only these functions are allowed: {', '.join(sorted(_FUNCS))}")
            fn, args = node.func.id, node.args
            if fn in ("diff", "rate", "abs", "sqrt") and len(args) != 1:
                raise DerivedError(f"derived '{name}': {fn} takes one argument")
            if fn in ("lag", *_WINDOWED):
                window = args[1] if len(args) == 2 else None
                if not (isinstance(window, ast.Constant) and isinstance(window.value, int)
                        and not isinstance(window.value, bool) and 1 <= window.value <= MAX_WINDOW):
                    raise DerivedError(f"derived '{name}': {fn}(x, n) needs a whole-number n from 1 to {MAX_WINDOW}")
                self.count += 1
                inner = sub(args[0])
                return inner + (window.value if fn == "lag" else window.value - 1)
            if fn in ("min", "max", "norm") and not args:
                raise DerivedError(f"derived '{name}': {fn} needs at least one argument")
            inner = max((sub(a) for a in args), default=0)
            return inner + (1 if fn in ("diff", "rate") else 0)
        raise DerivedError(f"derived '{name}': unsupported syntax ({type(node).__name__})")


def _window_of(call: ast.Call) -> int:
    window = call.args[1]
    assert isinstance(window, ast.Constant) and isinstance(window.value, int)
    return window.value


class DerivedEngine:
    """Evaluates derived signals sample by sample for ONE episode. Call ``reset()`` between episodes."""

    def __init__(self, defs: Iterable[DerivedDef], raw_names: Iterable[str]) -> None:
        known = set(raw_names)
        self._defs: list[_Compiled] = []
        warmups: dict[str, int] = {}
        for d in defs:
            if d.name in known:
                raise DerivedError(f"derived '{d.name}' has the same name as an existing signal")
            c = _Compiled(d, known, warmups)
            warmups[d.name] = c.warmup
            known.add(d.name)
            self._defs.append(c)
        self.names = [c.definition.name for c in self._defs]
        self.warmup = max(warmups.values(), default=0)
        self.reset()

    def reset(self) -> None:
        self._state: dict[int, Any] = {}
        self._t_prev: float | None = None

    def step(self, raw: Mapping[str, Any], t_s: float) -> dict[str, float | None]:
        dt = None if self._t_prev is None else t_s - self._t_prev
        self._t_prev = t_s
        values: dict[str, float | None] = {k: _num(v) for k, v in raw.items()}
        for c in self._defs:
            values[c.definition.name] = self._eval(c.root, values, dt)
        return {n: values[n] for n in self.names}

    def _eval(self, node: ast.AST, vals: Mapping[str, float | None], dt: float | None) -> float | None:
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            return dt if node.id == "dt" else vals.get(node.id)
        if isinstance(node, ast.UnaryOp):
            v = self._eval(node.operand, vals, dt)
            return None if v is None else (-v if isinstance(node.op, ast.USub) else v)
        if isinstance(node, ast.BinOp):
            a, b = self._eval(node.left, vals, dt), self._eval(node.right, vals, dt)
            if a is None or b is None:
                return None
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            return None if b == 0 else a / b
        assert isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        fn = node.func.id
        key = id(node)
        if fn in ("lag", *_WINDOWED):
            x = self._eval(node.args[0], vals, dt)
            n = _window_of(node)
            hist = self._state.setdefault(key, deque(maxlen=n + 1 if fn == "lag" else n))
            hist.append(x)
            if fn == "lag":
                return hist[0] if len(hist) == n + 1 else None
            if len(hist) < n or any(v is None for v in hist):
                return None
            data = [float(v) for v in hist]
            return max(data) if fn == "win_max" else min(data) if fn == "win_min" else sum(data) / n
        args = [self._eval(a, vals, dt) for a in node.args]
        if fn in ("diff", "rate"):
            prev = self._state.get(key)
            self._state[key] = args[0]
            if prev is None or args[0] is None:
                return None
            d = args[0] - prev
            if fn == "diff":
                return d
            return None if dt is None or dt <= 0 else d / dt
        if any(a is None for a in args):
            return None
        nums = [float(a) for a in args if a is not None]
        if fn == "abs":
            return abs(nums[0])
        if fn == "sqrt":
            return None if nums[0] < 0 else math.sqrt(nums[0])
        if fn == "min":
            return min(nums)
        if fn == "max":
            return max(nums)
        return math.sqrt(sum(v * v for v in nums))  # norm
