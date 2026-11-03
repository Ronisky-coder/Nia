"""YAML loading for profiles and rule packs.

Safe loading only (``yaml.safe_load`` semantics) and a loader that REJECTS duplicate mapping
keys: plain YAML silently keeps the last duplicate, which could quietly change a limit or
disable a rule. Every error names the file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from nia.spec.models import MachineProfile, Rule


class LoadError(ValueError):
    """A profile or rule file could not be loaded; the message names the file."""


class _UniqueKeyLoader(yaml.SafeLoader):  # type: ignore[misc]  # pyyaml ships no stubs
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if key in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, f"duplicate key '{key}'", key_node.start_mark
                )
            seen.add(key)
        result: dict[Any, Any] = super().construct_mapping(node, deep)
        return result


def _read(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LoadError(f"{path}: cannot read file: {exc}") from exc
    try:
        return yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as exc:
        raise LoadError(f"{path}: invalid YAML: {exc}") from exc


def load_profile(path: str | Path) -> MachineProfile:
    path = Path(path)
    data = _read(path)
    if not isinstance(data, dict):
        raise LoadError(f"{path}: a profile must be a YAML mapping")
    try:
        return MachineProfile.model_validate(data)
    except ValidationError as exc:
        raise LoadError(f"{path}: {exc}") from exc


def load_rules(path: str | Path) -> list[Rule]:
    path = Path(path)
    data = _read(path)
    if not isinstance(data, list):
        raise LoadError(f"{path}: a rule pack must be a YAML list of rules")
    rules: list[Rule] = []
    for index, item in enumerate(data):
        item = _normalise_rule(item)
        try:
            rules.append(Rule.model_validate(item))
        except ValidationError as exc:
            raise LoadError(f"{path}: rule #{index + 1}: {exc}") from exc
    return rules


def _normalise_rule(item: Any) -> Any:
    """YAML turns an unquoted ``true``/``false`` into a boolean; rule conditions are strings."""
    if not isinstance(item, dict):
        return item
    fixed = dict(item)
    for key in ("when", "require"):
        value = fixed.get(key)
        if isinstance(value, bool):
            fixed[key] = "true" if value else "false"
        elif isinstance(value, list):
            fixed[key] = [("true" if v else "false") if isinstance(v, bool) else v for v in value]
    return fixed
