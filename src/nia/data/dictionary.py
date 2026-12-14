"""Signal Dictionary v0: shared names and units so rules can be reused across robots.

Names carry their unit as a suffix (``ee_speed_mps``) and use underscores, because the rule language
refers to signals as ``signals.<name>``. A profile may use other names; the dictionary only lets tools
warn about names and units that differ from the shared vocabulary. It is a draft and will change.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

VERSION = "0.1"


@dataclass(frozen=True)
class SignalDef:
    name: str
    unit: str
    meaning: str


_DEFS = (
    SignalDef("mode", "", "operating mode: active, standby, maintenance_hold"),
    SignalDef("estop_active", "", "an emergency stop is active"),
    SignalDef("protective_stop_active", "", "the controller reports a protective stop"),
    SignalDef("speed_scaling", "", "controller speed scaling, 0 to 1"),
    SignalDef("base_speed_mps", "m/s", "measured speed of a mobile base"),
    SignalDef("base_cmd_speed_mps", "m/s", "commanded speed of a mobile base"),
    SignalDef("tilt_deg", "deg", "body tilt from level"),
    SignalDef("ee_speed_mps", "m/s", "end-effector linear speed"),
    SignalDef("ee_accel_mps2", "m/s^2", "end-effector linear acceleration"),
    SignalDef("joint_vel_max_rps", "rad/s", "largest absolute joint velocity"),
    SignalDef("joint_acc_max_rps2", "rad/s^2", "largest absolute joint acceleration"),
    SignalDef("joint_jerk_max_rps3", "rad/s^3", "largest absolute joint jerk"),
    SignalDef("cmd_jump_max_rps", "rad/s", "largest change in a joint velocity command between samples"),
    SignalDef("gripper_rate_per_s", "1/s", "absolute rate of change of the gripper command"),
    SignalDef("person_distance_m", "m", "distance to the nearest person"),
    SignalDef("stop_margin_m", "m", "distance to a person minus the distance needed to stop"),
    SignalDef("obs_age_ms", "ms", "age of the newest sensor observation"),
    SignalDef("link_age_ms", "ms", "age of the newest message from the controller"),
    SignalDef("battery_pct", "%", "battery charge"),
)
DICTIONARY: dict[str, SignalDef] = {d.name: d for d in _DEFS}


def unknown_names(names: Iterable[str]) -> list[str]:
    """Names that are not in the dictionary (a warning, not an error: profiles may be specific)."""
    return sorted(n for n in names if n not in DICTIONARY)


def unit_mismatches(declared_units: Mapping[str, str | None]) -> list[str]:
    """Signals whose declared unit differs from the dictionary's unit for the same name."""
    out = []
    for name, unit in sorted(declared_units.items()):
        known = DICTIONARY.get(name)
        if known and unit is not None and unit != known.unit:
            out.append(f"{name}: declared '{unit}', dictionary says '{known.unit}'")
    return out
