"""Run traces: one JSON Lines file per episode (header line, then one object per step).

The compositor and the metrics read traces, never the simulator, so results are re-computable
and videos are built from the same data as the numbers.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

TRACE_VERSION = 1
_HEADER_KEYS = {"v", "scenario", "seed", "config", "dt"}
_STEP_KEYS = {"step", "t", "signals", "decision"}


class TraceError(ValueError):
    pass


class TraceWriter:
    def __init__(self, path: Path, header: dict[str, Any]) -> None:
        missing = _HEADER_KEYS - {"v", *header} 
        if missing:
            raise TraceError(f"trace header missing keys: {sorted(missing)}")
        self._file = path.open("w", encoding="utf-8", newline="\n")
        self._file.write(json.dumps({"v": TRACE_VERSION, **header}, sort_keys=True) + "\n")

    def step(self, row: dict[str, Any]) -> None:
        missing = _STEP_KEYS - set(row)
        if missing:
            raise TraceError(f"trace step missing keys: {sorted(missing)}")
        self._file.write(json.dumps(row, sort_keys=True, default=float) + "\n")

    def close(self) -> None:
        self._file.close()


def read_trace(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        raise TraceError(f"{path}: empty trace")
    header = json.loads(lines[0])
    if header.get("v") != TRACE_VERSION:
        raise TraceError(f"{path}: unsupported trace version {header.get('v')!r}")
    missing = _HEADER_KEYS - set(header)
    if missing:
        raise TraceError(f"{path}: header missing keys: {sorted(missing)}")
    steps = [json.loads(ln) for ln in lines[1:]]
    for row in steps:
        if _STEP_KEYS - set(row):
            raise TraceError(f"{path}: step {row.get('step')!r} is missing keys")
    return header, steps
