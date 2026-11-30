"""Bounded rule compiler and evaluator (M1).

Rules use the section 6.2 format: a boolean ``when`` trigger plus a list of
boolean ``require`` conditions. Conditions support comparisons, ``in`` lists,
``and``/``or``/``not`` and unary minus on literals only: no calls, no
subscripts, no arithmetic, no loops, and evaluator recursion bounded by a
load-time depth cap. ``true``/``false`` are the boolean literals so rule
files read like YAML.

Anything the compiler cannot resolve statically (``permits.*``,
``changes.*``, ``baseline.*``, ``commands.*``) is looked up at runtime; anything missing or
mistyped there evaluates to UNKNOWN, which resolves per the rule's
``unknown`` policy (``violate`` by default). A FALSE ``when`` means the rule
does not apply; otherwise all ``require`` conditions must hold (Kleene AND).
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from math import isfinite
from typing import Any, NoReturn

from nia.core.arbiter import arbitrate
from nia.core.state import UNKNOWN, SafetyState, ScalarValue, TriState
from nia.spec import (
    RECORD,
    Decision,
    MachineProfile,
    Outcome,
    Rule,
    RuleClass,
    SignalType,
    UnknownPolicy,
)

MAX_EXPR_DEPTH = 32
"""Deepest AST nesting accepted in one condition (bounds evaluator recursion)."""

MAX_ATTR_DEPTH = 4
"""Deepest dotted path accepted (``permits.bypass.signers`` has depth 2)."""

_DYNAMIC_ROOTS = frozenset({"permits", "changes", "baseline", "commands"})
_KNOWN_ROOTS = frozenset({"signals", "limits"}) | _DYNAMIC_ROOTS
_IGNORE_FORBIDDEN_CLASSES = frozenset(
    {RuleClass.INTEGRITY, RuleClass.PERMIT, RuleClass.CHANGE, RuleClass.ENVELOPE, RuleClass.UNCERTAINTY}
)

OperandValue = ScalarValue | tuple[ScalarValue, ...]


class RuleLoadError(ValueError):
    """A rule pack cannot be compiled against its profile."""


class _Kind(Enum):
    BOOL = "bool"
    INT = "int"
    FLOAT = "float"
    STR = "str"
    DYNAMIC = "dynamic"
    LIST_BOOL = "list[bool]"
    LIST_NUM = "list[number]"
    LIST_STR = "list[str]"
    LIST_EMPTY = "list[empty]"


_NUMERIC = frozenset({_Kind.INT, _Kind.FLOAT})
_LISTS = frozenset({_Kind.LIST_BOOL, _Kind.LIST_NUM, _Kind.LIST_STR, _Kind.LIST_EMPTY})

_SIGNAL_KIND: dict[SignalType, _Kind] = {
    SignalType.BOOL: _Kind.BOOL,
    SignalType.INT: _Kind.INT,
    SignalType.FLOAT: _Kind.FLOAT,
    SignalType.ENUM: _Kind.STR,
    SignalType.STRING: _Kind.STR,
}

_ALLOWED_NODES: tuple[type[ast.AST], ...] = (
    ast.Expression,
    ast.Compare,
    ast.BoolOp,
    ast.UnaryOp,
    ast.Name,
    ast.Attribute,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Load,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.Is,
    ast.IsNot,
    ast.And,
    ast.Or,
    ast.Not,
    ast.UAdd,
    ast.USub,
)

_BANNED_LABELS: dict[type[ast.AST], str] = {
    ast.Call: "function calls",
    ast.Subscript: "subscripts",
    ast.Lambda: "lambdas",
    ast.IfExp: "inline if/else",
    ast.Dict: "dict literals",
    ast.Set: "set literals",
    ast.NamedExpr: "assignments",
    ast.JoinedStr: "f-strings",
    ast.BinOp: "arithmetic",
    ast.Await: "await",
}


@dataclass(frozen=True)
class CompiledCondition:
    source: str
    tree: ast.Expression


@dataclass(frozen=True)
class CompiledRule:
    rule: Rule
    when: CompiledCondition
    require: tuple[CompiledCondition, ...]
    outcomes: tuple[Outcome, ...]
    record: bool


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    violated: bool
    outcome: Outcome
    record: bool
    applicable: bool = True
    required: str = "TRUE"


@dataclass(frozen=True)
class EvalContext:
    state: SafetyState
    now_ms: int
    limits: Mapping[str, float]
    scopes: Mapping[str, Mapping[str, Any]]
    unknown_refs: set[str] = field(default_factory=set)


def _describe(node: ast.AST) -> str:
    label = _BANNED_LABELS.get(type(node))
    if label is not None:
        return f"{label} are not allowed in rule expressions"
    return f"unsupported expression element '{type(node).__name__}'"


def _is_number(value: Any) -> bool:
    return type(value) is int or isinstance(value, float)


def _eq_compatible(left: _Kind, right: _Kind) -> bool:
    return (
        left == right
        or (left in _NUMERIC and right in _NUMERIC)
        or left is _Kind.DYNAMIC
        or right is _Kind.DYNAMIC
    )


def _order_compatible(left: _Kind, right: _Kind) -> bool:
    return (
        (left in _NUMERIC and right in _NUMERIC)
        or left is _Kind.DYNAMIC
        or right is _Kind.DYNAMIC
    )


def compile_rule(rule: Rule, profile: MachineProfile) -> CompiledRule:
    """Parse and type-check one rule against a profile."""
    when = _compile_condition(rule, "when", rule.when, profile)
    require = tuple(
        _compile_condition(rule, f"require[{index}]", source, profile)
        for index, source in enumerate(rule.require)
    )
    outcomes = tuple(Outcome(action) for action in rule.on_violation if action != RECORD)
    if rule.unknown is UnknownPolicy.IGNORE:
        critical_class = rule.rule_class in _IGNORE_FORBIDDEN_CLASSES
        strong = any(o not in (Outcome.ALERT, Outcome.ALLOW) for o in outcomes)
        if critical_class or strong:
            raise RuleLoadError(
                f"rule '{rule.id}': 'unknown: ignore' is only allowed on informational rules "
                "(not integrity, permit, change, envelope or uncertainty classes, and only "
                "with ALERT outcomes)"
            )
    return CompiledRule(
        rule=rule,
        when=when,
        require=require,
        outcomes=outcomes,
        record=RECORD in rule.on_violation,
    )


def _compile_condition(
    rule: Rule, field: str, source: str, profile: MachineProfile
) -> CompiledCondition:
    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, RecursionError, ValueError) as exc:
        raise RuleLoadError(f"rule '{rule.id}' {field}: invalid expression: {exc}") from exc
    _check_structure(rule, field, tree)
    kind = _TypeChecker(rule, field, profile).check(tree.body)
    if kind is not _Kind.BOOL:
        raise RuleLoadError(
            f"rule '{rule.id}' {field}: condition must be boolean, got {kind.value}"
        )
    return CompiledCondition(source=source, tree=tree)


def _check_structure(rule: Rule, field: str, tree: ast.Expression) -> None:
    for node in ast.walk(tree):
        if isinstance(node, _ALLOWED_NODES):
            continue
        raise RuleLoadError(f"rule '{rule.id}' {field}: {_describe(node)}")
    stack: list[tuple[ast.AST, int]] = [(tree.body, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_EXPR_DEPTH:
            raise RuleLoadError(
                f"rule '{rule.id}' {field}: expression too deep (max {MAX_EXPR_DEPTH})"
            )
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))


class _TypeChecker:
    """Load-time type, unit and name checks for one condition."""

    def __init__(self, rule: Rule, field: str, profile: MachineProfile) -> None:
        self._rule = rule
        self._field = field
        self._profile = profile

    def _fail(self, message: str) -> NoReturn:
        raise RuleLoadError(f"rule '{self._rule.id}' {self._field}: {message}")

    def check(self, node: ast.expr) -> _Kind:
        if isinstance(node, ast.Constant):
            return self._check_constant(node)
        if isinstance(node, ast.Name):
            return self._check_name(node)
        if isinstance(node, ast.Attribute):
            return self._check_attribute(node)
        if isinstance(node, (ast.List, ast.Tuple)):
            return self._check_list(node)
        if isinstance(node, ast.UnaryOp):
            return self._check_unary(node)
        if isinstance(node, ast.BoolOp):
            return self._check_bool_op(node)
        if isinstance(node, ast.Compare):
            return self._check_compare(node)
        self._fail(_describe(node))

    def _check_constant(self, node: ast.Constant) -> _Kind:
        value = node.value
        if isinstance(value, bool):
            return _Kind.BOOL
        if isinstance(value, int):
            return _Kind.INT
        if isinstance(value, float):
            return _Kind.FLOAT
        if isinstance(value, str):
            return _Kind.STR
        self._fail(f"unsupported literal {value!r}")

    def _check_name(self, node: ast.Name) -> _Kind:
        if node.id in ("true", "false"):
            return _Kind.BOOL
        self._fail(
            f"unknown name '{node.id}'; use signals.<name>, limits.<name>, "
            "permits.<...>, changes.<...> or baseline.<...>"
        )

    def _split_path(self, node: ast.Attribute) -> tuple[str, list[str]]:
        parts: list[str] = []
        current: ast.expr = node
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        if not isinstance(current, ast.Name):
            self._fail("invalid dotted path")
        parts.reverse()
        return current.id, parts

    def _check_attribute(self, node: ast.Attribute) -> _Kind:
        root, path = self._split_path(node)
        if root not in _KNOWN_ROOTS:
            self._fail(f"unknown root '{root}'")
        if len(path) > MAX_ATTR_DEPTH:
            self._fail(f"path '{root}.{'.'.join(path)}' is too deep (max {MAX_ATTR_DEPTH})")
        if root == "signals":
            if len(path) != 1:
                self._fail(f"signals.{path[0]} has no attributes")
            signal = self._profile.signals.get(path[0])
            if signal is None:
                self._fail(f"unknown signal '{path[0]}'")
            return _SIGNAL_KIND[signal.type]
        if root == "limits":
            if len(path) != 1:
                self._fail(f"limits.{path[0]} has no attributes")
            if path[0] not in self._profile.limits:
                self._fail(f"unknown limit '{path[0]}'")
            return _Kind.FLOAT
        return _Kind.DYNAMIC

    def _check_list(self, node: ast.List | ast.Tuple) -> _Kind:
        kinds: set[_Kind] = set()
        for element in node.elts:
            if not isinstance(element, ast.Constant):
                self._fail("only literals are allowed inside [...]")
            kinds.add(self._check_constant(element))
        if not kinds:
            return _Kind.LIST_EMPTY
        if kinds == {_Kind.BOOL}:
            return _Kind.LIST_BOOL
        if kinds <= _NUMERIC:
            return _Kind.LIST_NUM
        if kinds == {_Kind.STR}:
            return _Kind.LIST_STR
        self._fail("mixed-type lists are not allowed")

    def _check_unary(self, node: ast.UnaryOp) -> _Kind:
        if isinstance(node.op, ast.Not):
            kind = self.check(node.operand)
            if kind not in (_Kind.BOOL, _Kind.DYNAMIC):
                self._fail(f"'not' needs a boolean operand, got {kind.value}")
            return _Kind.BOOL
        if isinstance(node.op, (ast.UAdd, ast.USub)):
            operand = node.operand
            if not isinstance(operand, ast.Constant) or not _is_number(operand.value):
                self._fail("unary minus only applies to numeric literals")
            return _Kind.INT if type(operand.value) is int else _Kind.FLOAT
        self._fail(f"unsupported operator '{type(node.op).__name__}'")

    def _check_bool_op(self, node: ast.BoolOp) -> _Kind:
        name = "and" if isinstance(node.op, ast.And) else "or"
        for value in node.values:
            kind = self.check(value)
            if kind not in (_Kind.BOOL, _Kind.DYNAMIC):
                self._fail(f"boolean '{name}' needs boolean operands, got {kind.value}")
        return _Kind.BOOL

    def _check_compare(self, node: ast.Compare) -> _Kind:
        if len(node.ops) != 1 or len(node.comparators) != 1:
            self._fail("chained comparisons are not supported")
        op = node.ops[0]
        if isinstance(op, (ast.Is, ast.IsNot)):
            self._fail(f"unsupported operator '{type(op).__name__}'")
        left = self.check(node.left)
        right = self.check(node.comparators[0])
        if isinstance(op, (ast.In, ast.NotIn)):
            word = "not in" if isinstance(op, ast.NotIn) else "in"
            return self._check_membership(word, left, right)
        if isinstance(op, (ast.Eq, ast.NotEq)):
            if left in _LISTS or right in _LISTS:
                self._fail("cannot compare lists")
            if not _eq_compatible(left, right):
                self._fail(f"cannot compare {left.value} with {right.value}")
        elif isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
            if not _order_compatible(left, right):
                self._fail(f"cannot order {left.value} with {right.value}")
        else:
            self._fail(f"unsupported operator '{type(op).__name__}'")
        self._check_units(node)
        return _Kind.BOOL

    def _check_membership(self, word: str, left: _Kind, right: _Kind) -> _Kind:
        if right not in _LISTS:
            self._fail(f"the right side of '{word}' must be a list literal")
        if right is _Kind.LIST_EMPTY or left is _Kind.DYNAMIC:
            return _Kind.BOOL
        if right is _Kind.LIST_NUM:
            match = left in _NUMERIC
        else:
            want = _Kind.BOOL if right is _Kind.LIST_BOOL else _Kind.STR
            match = left is want
        if not match:
            self._fail(f"cannot test {left.value} for membership in {right.value}")
        return _Kind.BOOL

    def _check_units(self, node: ast.Compare) -> None:
        left_unit = self._unit_of(node.left)
        right_unit = self._unit_of(node.comparators[0])
        if left_unit is not None and right_unit is not None and left_unit != right_unit:
            self._fail(f"unit mismatch: '{left_unit}' vs '{right_unit}'")

    def _unit_of(self, node: ast.expr) -> str | None:
        if not isinstance(node, ast.Attribute):
            return None
        root, path = self._split_path(node)
        if root != "signals" or len(path) != 1:
            return None
        signal = self._profile.signals.get(path[0])
        return signal.unit if signal is not None else None


def eval_condition(node: ast.expr, context: EvalContext) -> TriState:
    """Evaluate a compiled boolean condition with Kleene logic (no short-circuit)."""
    if isinstance(node, ast.Compare):
        return _eval_compare(node, context)
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            result = TriState.TRUE
            for value in node.values:
                result = result & eval_condition(value, context)
            return result
        result = TriState.FALSE
        for value in node.values:
            result = result | eval_condition(value, context)
        return result
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return ~eval_condition(node.operand, context)
    return _value_to_tristate(_eval_value(node, context))


def _eval_value(node: ast.expr, context: EvalContext) -> OperandValue:
    if isinstance(node, ast.Constant):
        return _constant_value(node.value)
    if isinstance(node, ast.Name):
        if node.id == "true":
            return True
        if node.id == "false":
            return False
        return UNKNOWN
    if isinstance(node, ast.Attribute):
        return _resolve(node, context)
    if isinstance(node, (ast.List, ast.Tuple)):
        values: list[ScalarValue] = []
        for element in node.elts:
            if isinstance(element, ast.Constant):
                values.append(_constant_value(element.value))
            else:
                values.append(UNKNOWN)
        return tuple(values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = node.operand
        if isinstance(operand, ast.Constant):
            literal = operand.value
            if isinstance(literal, (int, float)) and not isinstance(literal, bool):
                return -literal if isinstance(node.op, ast.USub) else literal
        return UNKNOWN
    return _tristate_to_value(eval_condition(node, context))


def _constant_value(value: Any) -> ScalarValue:
    if isinstance(value, (bool, int, float, str)):
        return value
    return UNKNOWN


def _tristate_to_value(state: TriState) -> ScalarValue:
    if state is TriState.TRUE:
        return True
    if state is TriState.FALSE:
        return False
    return UNKNOWN


def _value_to_tristate(value: OperandValue) -> TriState:
    if value is UNKNOWN:
        return TriState.UNKNOWN
    if type(value) is bool:
        return TriState.TRUE if value else TriState.FALSE
    return TriState.UNKNOWN


def _split_path_runtime(node: ast.Attribute) -> tuple[str, list[str]]:
    parts: list[str] = []
    current: ast.expr = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return "", []
    parts.reverse()
    return current.id, parts


def _resolve(node: ast.Attribute, context: EvalContext) -> ScalarValue:
    root, path = _split_path_runtime(node)
    value = _resolve_value(root, path, context)
    if value is UNKNOWN:
        context.unknown_refs.add(".".join([root, *path]))
    return value


def _resolve_value(root: str, path: list[str], context: EvalContext) -> ScalarValue:
    if root == "signals" and len(path) == 1:
        return context.state.get(path[0], context.now_ms)
    if root == "limits" and len(path) == 1:
        return context.limits.get(path[0], UNKNOWN)
    scope: Any = context.scopes.get(root, {})
    for key in path:
        if not isinstance(scope, Mapping):
            return UNKNOWN
        if key not in scope:
            return UNKNOWN
        scope = scope[key]
    return _scalar_or_unknown(scope)


def _scalar_or_unknown(value: Any) -> ScalarValue:
    if type(value) is bool:
        return value
    if type(value) is int:
        return value
    if isinstance(value, float):
        return value if isfinite(value) else UNKNOWN
    if isinstance(value, str):
        return value
    return UNKNOWN


def _eval_compare(node: ast.Compare, context: EvalContext) -> TriState:
    left = _eval_value(node.left, context)
    right = _eval_value(node.comparators[0], context)
    op = node.ops[0]
    if left is UNKNOWN or right is UNKNOWN:
        return TriState.UNKNOWN
    if isinstance(op, (ast.In, ast.NotIn)):
        return _eval_membership(op, left, right)
    if isinstance(op, (ast.Eq, ast.NotEq)):
        equal = _safe_equals(left, right)
        if equal is None:
            return TriState.UNKNOWN
        matched = equal if isinstance(op, ast.Eq) else not equal
        return TriState.TRUE if matched else TriState.FALSE
    if isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
        return _eval_ordering(op, left, right)
    return TriState.UNKNOWN


def _eval_membership(op: ast.cmpop, left: OperandValue, right: OperandValue) -> TriState:
    if left is UNKNOWN or not isinstance(right, tuple):
        return TriState.UNKNOWN
    matched = False
    mismatch = False
    for element in right:
        equal = _safe_equals(left, element)
        if equal is None:
            mismatch = True
        elif equal:
            matched = True
    if mismatch:
        return TriState.UNKNOWN
    found = matched if isinstance(op, ast.In) else not matched
    return TriState.TRUE if found else TriState.FALSE


def _safe_equals(left: OperandValue, right: OperandValue) -> bool | None:
    """Type-guarded equality. None means the runtime types are incompatible."""
    left_is_bool = type(left) is bool
    right_is_bool = type(right) is bool
    if left_is_bool or right_is_bool:
        if left_is_bool and right_is_bool:
            return left == right
        return None
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if isinstance(left, str) and isinstance(right, str):
        return left == right
    return None


def _eval_ordering(op: ast.cmpop, left: OperandValue, right: OperandValue) -> TriState:
    if type(left) is bool or type(right) is bool:
        return TriState.UNKNOWN
    if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
        return TriState.UNKNOWN
    if isinstance(op, ast.Lt):
        matched = left < right
    elif isinstance(op, ast.LtE):
        matched = left <= right
    elif isinstance(op, ast.Gt):
        matched = left > right
    elif isinstance(op, ast.GtE):
        matched = left >= right
    else:
        return TriState.UNKNOWN
    return TriState.TRUE if matched else TriState.FALSE


class RuleEngine:
    """A rule pack compiled against one profile. Every rule runs every cycle."""

    def __init__(
        self, profile: MachineProfile, rules: Iterable[Rule], *, allow_empty: bool = False
    ) -> None:
        seen: set[str] = set()
        compiled: list[CompiledRule] = []
        for rule in rules:
            if rule.id in seen:
                raise RuleLoadError(f"duplicate rule id '{rule.id}'")
            seen.add(rule.id)
            compiled.append(compile_rule(rule, profile))
        if not compiled and not allow_empty:
            raise RuleLoadError("rule pack is empty; refusing to allow everything silently")
        self._profile = profile
        self._compiled = tuple(compiled)

    @property
    def profile(self) -> MachineProfile:
        return self._profile

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return tuple(item.rule.id for item in self._compiled)

    def evaluate(
        self,
        state: SafetyState,
        now_ms: int,
        extra: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> Decision:
        """Evaluate every rule and arbitrate. Rule order cannot change the outcome."""
        if state.profile != self._profile:
            raise ValueError("state was built from a different profile")
        context = EvalContext(
            state=state,
            now_ms=now_ms,
            limits=self._profile.limits,
            scopes=self._scopes(extra),
        )
        results = [self._evaluate_rule(item, context) for item in self._compiled]
        return Decision(
            outcome=arbitrate([item.outcome for item in results]),
            record=any(item.record for item in results),
            violated_rules=[item.rule_id for item in results if item.violated],
            unknown_signals=sorted(context.unknown_refs),
            rule_results=[
                {
                    "rule_id": item.rule_id,
                    "applicable": item.applicable,
                    "required": item.required,
                    "violated": item.violated,
                    "outcome": item.outcome.value,
                }
                for item in results
            ],
        )

    @staticmethod
    def _scopes(extra: Mapping[str, Mapping[str, Any]] | None) -> Mapping[str, Mapping[str, Any]]:
        if extra is None:
            return {}
        return {root: scope for root, scope in extra.items() if isinstance(scope, Mapping)}

    @staticmethod
    def _evaluate_rule(compiled: CompiledRule, context: EvalContext) -> RuleResult:
        rule_id = compiled.rule.id
        if eval_condition(compiled.when.tree.body, context) is TriState.FALSE:
            return RuleResult(
                rule_id=rule_id, violated=False, outcome=Outcome.ALLOW, record=False,
                applicable=False, required="TRUE",
            )
        required = TriState.TRUE
        for condition in compiled.require:
            required = required & eval_condition(condition.tree.body, context)
        if required is TriState.TRUE:
            return RuleResult(rule_id=rule_id, violated=False, outcome=Outcome.ALLOW, record=False)
        if required is TriState.UNKNOWN and compiled.rule.unknown is UnknownPolicy.IGNORE:
            return RuleResult(
                rule_id=rule_id, violated=False, outcome=Outcome.ALLOW, record=False,
                required="UNKNOWN",
            )
        return RuleResult(
            rule_id=rule_id,
            violated=True,
            outcome=arbitrate(compiled.outcomes),
            record=compiled.record,
            required=required.name,
        )
