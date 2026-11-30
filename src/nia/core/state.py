"""Safety state: one typed, timestamped view of machine signals (M1).

Three-valued logic: every reading is TRUE, FALSE or UNKNOWN, and every
condition over readings resolves in Kleene logic. A signal that is missing,
stale (older than its per-signal max age), skewed (timestamp in the future)
or corrupted (non-finite float, out-of-range enum) reads as UNKNOWN, which
safety-critical rules resolve conservatively. Time is always passed in as
``now_ms``; the core never reads a clock, so evaluation is deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite

from nia.spec import MachineProfile, Signal, SignalType


class TriState(Enum):
    """Three-valued truth for rule conditions (Kleene logic, no short-circuit)."""

    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"

    def __and__(self, other: TriState) -> TriState:
        if not isinstance(other, TriState):
            raise TypeError(f"cannot combine TriState with {type(other).__name__}")
        if self is TriState.FALSE or other is TriState.FALSE:
            return TriState.FALSE
        if self is TriState.TRUE and other is TriState.TRUE:
            return TriState.TRUE
        return TriState.UNKNOWN

    def __or__(self, other: TriState) -> TriState:
        if not isinstance(other, TriState):
            raise TypeError(f"cannot combine TriState with {type(other).__name__}")
        if self is TriState.TRUE or other is TriState.TRUE:
            return TriState.TRUE
        if self is TriState.FALSE and other is TriState.FALSE:
            return TriState.FALSE
        return TriState.UNKNOWN

    def __invert__(self) -> TriState:
        if self is TriState.TRUE:
            return TriState.FALSE
        if self is TriState.FALSE:
            return TriState.TRUE
        return TriState.UNKNOWN

    def __bool__(self) -> bool:
        raise TypeError("TriState has no truth value; compare with TriState.TRUE/FALSE explicitly")


class _Unknown:
    """The single UNKNOWN reading marker. Has no truth value by design."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNKNOWN"

    def __bool__(self) -> bool:
        raise TypeError("UNKNOWN has no truth value; compare with 'is UNKNOWN' explicitly")


UNKNOWN = _Unknown()

ScalarValue = bool | int | float | str | _Unknown
"""A signal reading: a scalar, or UNKNOWN for missing/stale/corrupt data."""


@dataclass(frozen=True)
class Reading:
    """One timestamped reading. ``value`` is UNKNOWN for corrupted telemetry."""

    value: ScalarValue
    timestamp_ms: int


class SafetyState:
    """Typed signal store bound to one profile. Adapters write, the engine reads."""

    def __init__(self, profile: MachineProfile, *, strict: bool = True) -> None:
        self._profile = profile
        self._readings: dict[str, Reading] = {}
        self._strict = strict
        self.fault_counts: dict[str, int] = {}
        """Per-signal count of wrong-typed updates (non-strict mode stores UNKNOWN)."""
        self.rejected_counts: dict[str, int] = {}
        """Per-signal count of out-of-order updates that were ignored."""
        self.last_error: dict[str, str] = {}

    @property
    def profile(self) -> MachineProfile:
        return self._profile

    def update(self, name: str, value: bool | int | float | str, timestamp_ms: int) -> None:
        """Store a reading. ``timestamp_ms`` should be the runtime's own receive time.

        Out-of-order updates (older than the stored reading) are ignored and counted. Wrong
        names or Python types are adapter bugs: ValueError in strict mode, otherwise the
        signal is stored as UNKNOWN and the fault is counted (fail closed, never crash).
        Corrupt values (non-finite floats, out-of-range enums) become UNKNOWN."""
        signal = self._profile.signals.get(name)
        if signal is None:
            if self._strict:
                raise ValueError(f"unknown signal '{name}'")
            self.fault_counts[name] = self.fault_counts.get(name, 0) + 1
            self.last_error[name] = f"unknown signal '{name}'"
            return
        existing = self._readings.get(name)
        if existing is not None and timestamp_ms < existing.timestamp_ms:
            self.rejected_counts[name] = self.rejected_counts.get(name, 0) + 1
            return
        try:
            coerced = self._coerce(signal, name, value)
        except ValueError as exc:
            if self._strict:
                raise
            self.fault_counts[name] = self.fault_counts.get(name, 0) + 1
            self.last_error[name] = str(exc)
            coerced = UNKNOWN
        self._readings[name] = Reading(value=coerced, timestamp_ms=timestamp_ms)

    def mark_unknown(self, name: str, timestamp_ms: int) -> None:
        """Force a signal to UNKNOWN (for example when its whole data source failed)."""
        if name not in self._profile.signals:
            return
        self._readings[name] = Reading(value=UNKNOWN, timestamp_ms=timestamp_ms)

    def get(self, name: str, now_ms: int) -> ScalarValue:
        """Read a signal. Missing, stale or future-dated readings are UNKNOWN."""
        signal = self._profile.signals.get(name)
        if signal is None:
            raise ValueError(f"unknown signal '{name}'")
        reading = self._readings.get(name)
        if reading is None:
            return UNKNOWN
        age_ms = now_ms - reading.timestamp_ms
        if age_ms < 0 or age_ms > signal.max_age_ms:
            return UNKNOWN
        return reading.value

    @staticmethod
    def _coerce(signal: Signal, name: str, value: bool | int | float | str) -> ScalarValue:
        if signal.type is SignalType.BOOL:
            if type(value) is not bool:
                raise ValueError(f"signal '{name}': expects bool, got {type(value).__name__}")
            return value
        if signal.type is SignalType.INT:
            if type(value) is not int:
                raise ValueError(f"signal '{name}': expects int, got {type(value).__name__}")
            return value
        if signal.type is SignalType.FLOAT:
            if type(value) is bool or not isinstance(value, (int, float)):
                raise ValueError(
                    f"signal '{name}': expects float, got {type(value).__name__}"
                )
            result = float(value)
            return result if isfinite(result) else UNKNOWN
        if signal.type is SignalType.ENUM:
            if not isinstance(value, str):
                raise ValueError(f"signal '{name}': expects str, got {type(value).__name__}")
            if signal.values is None or value not in signal.values:
                return UNKNOWN
            return value
        if not isinstance(value, str):
            raise ValueError(f"signal '{name}': expects str, got {type(value).__name__}")
        return value
