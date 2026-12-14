"""Dataset readers: turn CSV, JSON Lines or Parquet tables into episodes of named signals.

A replay config (YAML) says which files to read and how table columns map to profile signals:

    format: csv                  # csv | jsonl | parquet (parquet needs: pip install pyarrow)
    files: ["data/*.csv"]        # globs, relative to this config file
    episode: episode_index       # column that identifies the episode (omit: one episode per file)
    time: {column: timestamp, unit: s}     # or {hz: 15} when rows have no timestamp
    signals:
      joint_vel_0: {column: action.joint_velocity, index: 0}   # element of a list-valued column
      mode: {constant: active}
"""

from __future__ import annotations

import csv
import glob
import json
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from nia.spec.loader import LoadError, _read

_FACTOR = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9}
_FORMATS = ("csv", "jsonl", "parquet")


@dataclass(frozen=True)
class Source:
    column: str | None = None
    index: int | None = None
    constant: Any = None
    is_constant: bool = False


@dataclass(frozen=True)
class ReplayConfig:
    fmt: str
    files: tuple[Path, ...]
    episode_col: str | None
    time_col: str | None
    time_unit: str
    hz: float | None
    signals: dict[str, Source]
    path: Path


@dataclass
class Episode:
    id: str
    times: list[float]
    rows: list[dict[str, Any]]


def load_replay_config(path: str | Path) -> ReplayConfig:
    path = Path(path)
    data = _read(path)
    if not isinstance(data, dict):
        raise LoadError(f"{path}: a replay config must be a YAML mapping")
    fmt = str(data.get("format", ""))
    if fmt not in _FORMATS:
        raise LoadError(f"{path}: format must be one of {', '.join(_FORMATS)}")
    patterns = data.get("files")
    if not isinstance(patterns, list) or not patterns:
        raise LoadError(f"{path}: 'files' must be a list of file patterns")
    files: list[Path] = []
    for pattern in patterns:
        files.extend(Path(p) for p in sorted(glob.glob(str(path.parent / str(pattern)), recursive=True)))
    if not files:
        raise LoadError(f"{path}: no files match {patterns}")
    time = data.get("time") or {}
    if not isinstance(time, dict) or not (time.get("column") or time.get("hz")):
        raise LoadError(f"{path}: 'time' needs a column or hz")
    unit = str(time.get("unit", "s"))
    if unit not in _FACTOR:
        raise LoadError(f"{path}: time unit must be one of {', '.join(_FACTOR)}")
    raw_signals = data.get("signals")
    if not isinstance(raw_signals, dict) or not raw_signals:
        raise LoadError(f"{path}: 'signals' must map signal names to sources")
    signals: dict[str, Source] = {}
    for name, spec in raw_signals.items():
        if not isinstance(spec, dict) or not ("column" in spec or "constant" in spec):
            raise LoadError(f"{path}: signal '{name}' needs a 'column' or a 'constant'")
        if "constant" in spec:
            signals[str(name)] = Source(constant=spec["constant"], is_constant=True)
        else:
            idx = spec.get("index")
            if idx is not None and (not isinstance(idx, int) or isinstance(idx, bool) or idx < 0):
                raise LoadError(f"{path}: signal '{name}' index must be a non-negative whole number")
            signals[str(name)] = Source(column=str(spec["column"]), index=idx)
    return ReplayConfig(
        fmt=fmt, files=tuple(files), episode_col=data.get("episode"),
        time_col=time.get("column"), time_unit=unit, hz=float(time["hz"]) if time.get("hz") else None,
        signals=signals, path=path,
    )


def _convert(v: Any) -> float | str | bool | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        if s.lower() in ("true", "false"):
            return s.lower() == "true"
        try:
            f = float(s)
        except ValueError:
            return s
        return f if math.isfinite(f) else None
    return None


def extract(row: dict[str, Any], src: Source) -> float | str | bool | None:
    if src.is_constant:
        return cast("float | str | bool | None", src.constant)
    assert src.column is not None
    value = row.get(src.column)
    if src.index is not None:
        if not isinstance(value, (list, tuple)) or src.index >= len(value):
            return None
        value = value[src.index]
    return _convert(value)


def _needed_columns(cfg: ReplayConfig) -> list[str]:
    cols = {s.column for s in cfg.signals.values() if s.column}
    cols |= {c for c in (cfg.episode_col, cfg.time_col) if c}
    return sorted(c for c in cols if c)


def _iter_rows(cfg: ReplayConfig) -> Iterator[tuple[Path, dict[str, Any]]]:
    for path in cfg.files:
        if cfg.fmt == "csv":
            with path.open(newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    yield path, dict(row)
        elif cfg.fmt == "jsonl":
            with path.open(encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        yield path, json.loads(line)
        else:
            try:
                import pyarrow.parquet as pq
            except ImportError as exc:
                raise LoadError("reading Parquet needs pyarrow: pip install pyarrow") from exc
            pf = pq.ParquetFile(str(path))
            for batch in pf.iter_batches(batch_size=4096, columns=_needed_columns(cfg)):
                for row in batch.to_pylist():
                    yield path, row


def iter_episodes(
    cfg: ReplayConfig, *, stride: int = 1, max_episodes: int | None = None,
    stats: dict[str, int] | None = None, episode_filter: Callable[[str], bool] | None = None,
) -> Iterator[Episode]:
    """Yield episodes one at a time (memory stays small). Rows of one episode must be contiguous."""
    if stride < 1:
        raise ValueError("stride must be 1 or more")
    stats = stats if stats is not None else {}
    stats.setdefault("non_contiguous", 0)
    stats.setdefault("rows", 0)
    finished: set[str] = set()
    current: str | None = None
    times: list[float] = []
    rows: list[dict[str, Any]] = []
    k = 0
    yielded = 0
    included = True

    def flush() -> Episode | None:
        return Episode(current, times, rows) if current is not None and times else None

    for path, row in _iter_rows(cfg):
        stats["rows"] += 1
        ep_id = str(row.get(cfg.episode_col)) if cfg.episode_col else path.stem
        if ep_id != current:
            done = flush()
            if done is not None:
                finished.add(done.id)
                yield done
                yielded += 1
                if max_episodes is not None and yielded >= max_episodes:
                    return
            if ep_id in finished:
                stats["non_contiguous"] += 1
            current, times, rows, k = ep_id, [], [], 0
            included = episode_filter is None or episode_filter(ep_id)
        if included and k % stride == 0:
            if cfg.time_col:
                t = _convert(row.get(cfg.time_col))
                if not isinstance(t, float):
                    raise LoadError(f"episode {ep_id}: a row has no usable time in '{cfg.time_col}'")
                t *= _FACTOR[cfg.time_unit]
            else:
                assert cfg.hz
                t = k / cfg.hz
            times.append(t)
            rows.append({name: extract(row, src) for name, src in cfg.signals.items()})
        k += 1
    done = flush()
    if done is not None:
        yield done
