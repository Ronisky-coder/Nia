"""Pydantic v2 models for profiles, rules and decisions (nia-spec scaffold)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RECORD = "RECORD"
"""Evidence action: a violated rule carrying RECORD must write an evidence record."""


class SignalType(StrEnum):
    """Scalar types a signal reading may carry."""

    BOOL = "bool"
    INT = "int"
    FLOAT = "float"
    ENUM = "enum"
    STRING = "string"


class Signal(BaseModel):
    """One typed, freshness-limited signal declared by a Machine Profile."""

    name: str = Field(min_length=1)
    type: SignalType
    unit: str | None = None
    values: list[str] | None = None
    max_age_ms: int = Field(gt=0)
    source: str | None = None

    @model_validator(mode="after")
    def _check_values(self) -> Signal:
        if self.type is SignalType.ENUM:
            if not self.values:
                raise ValueError(
                    f"signal '{self.name}': enum signals need a non-empty 'values' list"
                )
        elif self.values is not None:
            raise ValueError(f"signal '{self.name}': 'values' is only allowed for enum signals")
        return self


class Action(BaseModel):
    """A restriction the arbiter may emit, bound to a machine target."""

    type: str = Field(min_length=1)
    target: str = Field(min_length=1)


class MachineProfile(BaseModel):
    """Signals, limits and actions for one machine type."""

    profile: str = Field(min_length=1)
    version: str = Field(min_length=1)
    signals: dict[str, Signal] = Field(default_factory=dict)
    limits: dict[str, float] = Field(default_factory=dict)
    actions: dict[str, Action] = Field(default_factory=dict)

    @field_validator("signals", mode="before")
    @classmethod
    def _normalize_signals(cls, value: Any) -> Any:
        if isinstance(value, list):
            return cls._signals_from_list(value)
        if isinstance(value, dict):
            normalized: dict[str, Any] = {}
            for name, item in value.items():
                if isinstance(item, dict):
                    attrs = dict(item)
                    attrs.setdefault("name", name)
                    normalized[name] = attrs
                else:
                    normalized[name] = item
            return normalized
        return value

    @classmethod
    def _signals_from_list(cls, value: list[Any]) -> dict[str, Any]:
        normalized: dict[str, Any] = {}
        for item in value:
            name: str
            if isinstance(item, Signal):
                name = item.name
            elif isinstance(item, dict):
                raw_name = item.get("name")
                if not isinstance(raw_name, str) or not raw_name:
                    raise ValueError("every signal needs a non-empty 'name'")
                name = raw_name
            else:
                raise ValueError(f"invalid signal entry: {item!r}")
            if name in normalized:
                raise ValueError(f"duplicate signal '{name}'")
            normalized[name] = item
        return normalized


class RuleClass(StrEnum):
    """Rule classes from ARCHITECTURE section 6.3."""

    ENVELOPE = "envelope"
    INTEGRITY = "integrity"
    PERMIT = "permit"
    CHANGE = "change"
    UNCERTAINTY = "uncertainty"
    PRESSURE = "pressure"
    AUTHENTICITY = "authenticity"


class UnknownPolicy(StrEnum):
    """How a rule resolves an UNKNOWN require result."""

    VIOLATE = "violate"
    IGNORE = "ignore"


class Outcome(StrEnum):
    """Arbiter outcomes from ARCHITECTURE section 5.3."""

    ALLOW = "ALLOW"
    ALERT = "ALERT"
    MODIFY = "MODIFY"
    HOLD = "HOLD"
    VETO = "VETO"
    SAFE_STOP = "SAFE_STOP"
    HANDOVER = "HANDOVER"


class Rule(BaseModel):
    """One declarative safety rule (ARCHITECTURE section 6.2)."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    rule_class: RuleClass = Field(alias="class")
    when: str = Field(min_length=1)
    require: list[str] = Field(min_length=1)
    unknown: UnknownPolicy = UnknownPolicy.VIOLATE
    on_violation: list[str] = Field(min_length=1)
    mapping: str | None = None

    @field_validator("require", mode="before")
    @classmethod
    def _single_require_to_list(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [value]
        return value

    @model_validator(mode="after")
    def _check_actions_and_conditions(self) -> Rule:
        if not self.when.strip():
            raise ValueError(f"rule '{self.id}': empty when condition")
        for condition in self.require:
            if not condition.strip():
                raise ValueError(f"rule '{self.id}': empty require condition")
        known = {outcome.value for outcome in Outcome} | {RECORD}
        for action in self.on_violation:
            if action not in known:
                raise ValueError(f"rule '{self.id}': unknown on_violation action '{action}'")
        if all(action == RECORD for action in self.on_violation):
            raise ValueError(f"rule '{self.id}': on_violation must name at least one outcome")
        return self


class Decision(BaseModel):
    """The arbiter's combined result for one evaluation cycle."""

    outcome: Outcome = Outcome.ALLOW
    record: bool = False
    violated_rules: list[str] = Field(default_factory=list)
    unknown_signals: list[str] = Field(default_factory=list)
    rule_results: list[dict[str, Any]] = Field(default_factory=list)
