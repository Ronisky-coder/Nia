"""Load a profile directory (profile.yaml + rules.yaml) into a compiled rule engine."""

from __future__ import annotations

from pathlib import Path

from nia.core.rules import RuleEngine, RuleLoadError
from nia.spec.loader import LoadError, load_profile, load_rules
from nia.spec.models import MachineProfile


def load_pack(directory: str | Path) -> tuple[MachineProfile, RuleEngine]:
    """Return (profile, engine). Errors name the file; rule errors name the rule."""
    directory = Path(directory)
    profile = load_profile(directory / "profile.yaml")
    rules_path = directory / "rules.yaml"
    rules = load_rules(rules_path)
    try:
        return profile, RuleEngine(profile, rules)
    except RuleLoadError as exc:
        raise LoadError(f"{rules_path}: {exc}") from exc
