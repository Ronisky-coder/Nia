"""Scenario files: what happens, to whom, and what counts as passing (committed before the
held-out evaluation, so thresholds cannot be tuned to the results)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nia.spec.loader import LoadError, _read

EVENT_KINDS = {"mode_change", "sensor_dropout", "command", "glitch"}
OPS = {"<=", ">=", "<", ">"}
STATS = {"median", "rate", "mean"}


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    env: str
    duration_s: float
    person: dict[str, Any] | None
    events: tuple[dict[str, Any], ...]
    criteria: tuple[dict[str, Any], ...]
    notes: str = ""
    speed: float = 1.1
    extra: dict[str, Any] = field(default_factory=dict)


def load_scenario(path: str | Path) -> Scenario:
    path = Path(path)
    data = _read(path)
    if not isinstance(data, dict):
        raise LoadError(f"{path}: a scenario must be a YAML mapping")

    def need(key: str, kind: type | tuple[type, ...]) -> Any:
        if key not in data or not isinstance(data[key], kind):
            raise LoadError(f"{path}: field '{key}' is missing or has the wrong type")
        return data[key]

    duration = float(need("duration_s", (int, float)))
    if duration <= 0:
        raise LoadError(f"{path}: duration_s must be positive")
    events = need("events", list)
    for ev in events:
        if not isinstance(ev, dict) or ev.get("kind") not in EVENT_KINDS:
            raise LoadError(f"{path}: unknown event {ev!r}; allowed kinds: {sorted(EVENT_KINDS)}")
        if not isinstance(ev.get("at_s"), (int, float)):
            raise LoadError(f"{path}: event {ev.get('kind')} needs a numeric 'at_s'")
    criteria = data.get("pass_criteria", [])
    for c in criteria:
        if c.get("op") not in OPS or c.get("stat") not in STATS or "metric" not in c:
            raise LoadError(f"{path}: bad pass criterion {c!r}")
    person = data.get("person")
    if person is not None and not isinstance(person, dict):
        raise LoadError(f"{path}: 'person' must be a mapping")
    return Scenario(
        id=str(need("id", str)), title=str(need("title", str)), env=str(need("env", str)),
        duration_s=duration, person=person, events=tuple(events), criteria=tuple(criteria),
        notes=str(data.get("notes", "")), speed=float(data.get("speed", 1.1)),
    )
