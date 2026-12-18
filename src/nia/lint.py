"""Static checks for a profile pack (profile.yaml, rules.yaml, optional derived.yaml).

``nia lint`` reports every problem it can find in one pass, with stable codes, instead of stopping at the
first error. It reads files only: nothing is evaluated and no robot or data is needed.

Levels: ERROR (the pack cannot be loaded or is contradictory), WARNING (loads, but probably not what you
meant, or a rule cannot fire), INFO (a note, for example a name outside the shared dictionary).
"""

from __future__ import annotations

import ast
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from nia.core.rules import RuleEngine, RuleLoadError
from nia.data.derive import DerivedDef, DerivedEngine, DerivedError, load_derived
from nia.data.dictionary import unit_mismatches, unknown_names
from nia.spec.loader import LoadError, load_profile, load_rules

DISABLED_AT = 1.0e5
_SIG = re.compile(r"signals\.([A-Za-z_]\w*)")
_LIM = re.compile(r"limits\.([A-Za-z_]\w*)")
_FUNCS = {"abs", "sqrt", "min", "max", "norm", "diff", "rate", "lag", "win_max", "win_min", "win_mean"}


@dataclass(frozen=True)
class Finding:
    level: str
    code: str
    message: str
    where: str

    def as_dict(self) -> dict[str, str]:
        return {"level": self.level, "code": self.code, "message": self.message, "where": self.where}


def _names_in(expr: str) -> set[str]:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} - {"dt"} - _FUNCS


def lint_pack(pack_dir: str | Path) -> list[Finding]:
    pack = Path(pack_dir)
    out: list[Finding] = []

    def add(level: str, code: str, message: str, where: str) -> None:
        out.append(Finding(level, code, message, where))

    try:
        profile = load_profile(pack / "profile.yaml")
    except LoadError as exc:
        return [Finding("ERROR", "L001", str(exc), "profile.yaml")]
    try:
        rules = load_rules(pack / "rules.yaml")
    except LoadError as exc:
        return [Finding("ERROR", "L002", str(exc), "rules.yaml")]
    if not rules:
        add("ERROR", "L003", "the rule pack is empty: it would allow everything silently", "rules.yaml")

    signals = set(profile.signals)
    limits = profile.limits
    used_signals: set[str] = set()
    used_limits: set[str] = set()
    rules_by_limit: dict[str, list[str]] = defaultdict(list)
    same_logic: dict[tuple[str, tuple[str, ...]], list[tuple[str, tuple[str, ...]]]] = defaultdict(list)

    for rule in rules:
        where = f"rules.yaml: {rule.id}"
        text = " ".join([rule.when, *rule.require])
        sig_refs, lim_refs = set(_SIG.findall(text)), set(_LIM.findall(text))
        used_signals |= sig_refs
        used_limits |= lim_refs
        for lim in lim_refs:
            rules_by_limit[lim].append(rule.id)
        problems = [f"unknown signal '{s}'" for s in sorted(sig_refs - signals)]
        problems += [f"unknown limit '{x}'" for x in sorted(lim_refs - set(limits))]
        for p in problems:
            add("ERROR", "E101", p, where)
        if not problems:
            try:
                RuleEngine(profile, [rule])
            except RuleLoadError as exc:
                add("ERROR", "E102", str(exc), where)
        if rule.when.strip().lower() == "false":
            add("WARNING", "W201", "'when' is false, so this rule can never apply", where)
        if rule.require and all(r.strip().lower() == "true" for r in rule.require):
            add("WARNING", "W202", "'require' is always true, so this rule can never fire", where)
        key = (rule.when.strip(), tuple(sorted(r.strip() for r in rule.require)))
        same_logic[key].append((rule.id, tuple(sorted(rule.on_violation))))

    for entries in same_logic.values():
        if len(entries) > 1:
            ids = ", ".join(r for r, _ in entries)
            outcomes = {o for _, o in entries}
            level, code = ("WARNING", "W203") if len(outcomes) > 1 else ("INFO", "I201")
            note = "with different outcomes" if len(outcomes) > 1 else "with the same outcome"
            add(level, code, f"rules {ids} have identical conditions {note}", "rules.yaml")

    for name in sorted(signals - used_signals):
        add("WARNING", "W101", f"signal '{name}' is declared but no rule uses it", "profile.yaml")
    for name in sorted(set(limits) - used_limits):
        add("INFO", "I101", f"limit '{name}' is declared but no rule uses it (fine if an extractor reads it)",
            "profile.yaml")
    for name, value in sorted(limits.items()):
        if value >= DISABLED_AT:
            affected = ", ".join(rules_by_limit.get(name, [])) or "no rule"
            add("WARNING", "W102", f"limit '{name}' is the disabled placeholder ({value:g}); affects: {affected}",
                "profile.yaml")
    for name, value in sorted(limits.items()):
        if name.startswith("typical_"):
            hard = limits.get("hard_" + name[len("typical_"):])
            if hard is not None and value > hard:
                add("ERROR", "E201", f"'{name}' ({value:g}) is above its hard limit ({hard:g}); the typical "
                    "envelope must sit inside the hard limit", "profile.yaml")
    for name, sig in sorted(profile.signals.items()):
        if sig.max_age_ms > 10_000:
            add("INFO", "I102", f"signal '{name}' may be up to {sig.max_age_ms} ms old before it counts as stale",
                "profile.yaml")
    for msg in unit_mismatches({n: s.unit for n, s in profile.signals.items()}):
        add("WARNING", "W103", f"unit differs from the shared dictionary: {msg}", "profile.yaml")
    unknown = unknown_names(signals)
    if unknown:
        add("INFO", "I103", "names outside the shared signal dictionary: " + ", ".join(unknown), "profile.yaml")

    derived_path = pack / "derived.yaml"
    if derived_path.exists():
        try:
            defs = load_derived(derived_path)
        except LoadError as exc:
            add("ERROR", "E301", str(exc), "derived.yaml")
            defs = []
        defined: set[str] = set()
        all_derived = {d.name for d in defs}
        for d in defs:
            refs = _names_in(d.expr)
            later = sorted(n for n in refs if n in all_derived and n not in defined)
            if later:
                add("ERROR", "E303", f"derived '{d.name}' uses {', '.join(later)} before it is defined; "
                    "define it earlier in the file", f"derived.yaml: {d.name}")
            try:
                DerivedEngine([DerivedDef(d.name, d.expr, d.unit)], refs)
            except DerivedError as exc:
                add("ERROR", "E302", str(exc), f"derived.yaml: {d.name}")
            defined.add(d.name)
            if d.name not in signals:
                add("WARNING", "W301", f"derived signal '{d.name}' is not declared in profile.yaml, so no rule can "
                    "use it", f"derived.yaml: {d.name}")
    return out


_ORDER = {"ERROR": 0, "WARNING": 1, "INFO": 2}


def sort_findings(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (_ORDER[f.level], f.code, f.where))
