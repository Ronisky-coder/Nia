"""nia-spec: profiles, rules and evidence models with JSON Schema export (scaffold)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from nia.spec.models import (
    RECORD,
    Action,
    Decision,
    MachineProfile,
    Outcome,
    Rule,
    RuleClass,
    Signal,
    SignalType,
    UnknownPolicy,
)

__all__ = [
    "RECORD",
    "Action",
    "Decision",
    "MachineProfile",
    "Outcome",
    "Rule",
    "RuleClass",
    "SCHEMAS",
    "Signal",
    "SignalType",
    "UnknownPolicy",
    "export_schemas",
]

SCHEMAS: dict[str, dict[str, Any]] = {
    "MachineProfile": MachineProfile.model_json_schema(by_alias=True),
    "Signal": Signal.model_json_schema(by_alias=True),
    "Rule": Rule.model_json_schema(by_alias=True),
    "Decision": Decision.model_json_schema(by_alias=True),
}


def export_schemas(directory: Path) -> list[Path]:
    """Write one JSON Schema file per model into directory. Returns paths in name order."""
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in sorted(SCHEMAS):
        path = directory / f"{name}.schema.json"
        path.write_text(json.dumps(SCHEMAS[name], indent=2) + "\n", encoding="utf-8")
        written.append(path)
    return written
