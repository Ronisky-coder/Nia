"""Turn a RobotForge robot spec into a Nia Machine Profile and rule pack.

RobotForge (Apache-2.0, by its authors) is a design-time tool that produces validated robot
specs. Nia is a run-time safety layer. This module reads the documented JSON shape of a
RobotForge spec and derives defensible limits from its physics, so a Nia profile starts from
engineering estimates instead of guesses. No RobotForge code is included or imported.

Honesty rules (the same spirit as RobotForge's own CHECKED / NOT CHECKED reporting):
* Every number is labelled ``derived`` (computed from the spec), ``assumed`` (a stated rule of
  thumb you can override) or ``input`` (you supplied it). Nothing is silently invented.
* A limit that cannot be derived is NOT generated; it is listed under ``not_derived`` with the
  reason, and the rules that depend on it are left out.
* All numbers are first-order estimates for hard, level floors. They are not measurements and
  not a safety validation: calibrate on the real machine before relying on them.

Supported drivetrains: differential, skid_steer, ackermann, mecanum (wheeled ground robots).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

G = 9.81
SUPPORTED = ("differential", "skid_steer", "ackermann", "mecanum")
UNSUPPORTED = ("tracked", "multirotor", "quadruped", "humanoid", "robotic_arm")
RANGE_SENSORS = ("lidar_2d", "depth_camera", "ultrasonic")


class SpecError(ValueError):
    """The spec cannot be converted; the message says why."""


@dataclass(frozen=True)
class Assumptions:
    """Overridable rules of thumb. Each is recorded in provenance.json."""

    mu: float = 0.4                         # tyre-floor friction (conservative for hard floors)
    usable_torque_fraction: float = 0.4     # share of stall torque usable continuously
    brake_margin: float = 0.7               # extra margin on the deceleration estimate
    reaction_time_s: float = 0.2            # sensing, supervisory loop and actuation delay
    cg_height_fraction: float = 0.5         # centre of gravity at this fraction of body height
    tip_safety_factor: float = 2.0          # tilt limit = tip angle / this
    perception_budget_fraction: float = 0.5  # stop within this share of the sensing range
    zone_buffer_m: float = 0.3              # keep-out buffer added to the body length
    rest_speed_mps: float = 0.05            # "not moving" threshold (encoder noise floor)
    max_obs_age_ms: int = 250               # stale-data limit


@dataclass(frozen=True)
class Item:
    name: str
    value: float
    unit: str
    kind: str  # derived | assumed | input
    basis: str


@dataclass
class Derivation:
    robot: str
    drivetrain: str
    spec_sha256: str
    items: dict[str, Item] = field(default_factory=dict)
    not_derived: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def value(self, name: str) -> float | None:
        item = self.items.get(name)
        return item.value if item else None


def stop_distance_m(speed_mps: float, decel_mps2: float, reaction_time_s: float) -> float:
    """Distance travelled while reacting and then braking: v*t + v^2 / (2a)."""
    return speed_mps * reaction_time_s + speed_mps**2 / (2.0 * decel_mps2)


@dataclass(frozen=True)
class StopCalculator:
    """For extractors: compute ``stop_distance_m`` and ``stop_margin_m`` signals from provenance."""

    decel_mps2: float
    reaction_time_s: float

    def distance(self, speed_mps: float) -> float:
        return stop_distance_m(max(0.0, speed_mps), self.decel_mps2, self.reaction_time_s)

    def margin(self, person_distance_m: float, closing_speed_mps: float) -> float:
        return person_distance_m - self.distance(closing_speed_mps)

    @classmethod
    def from_provenance(cls, path: str | Path) -> StopCalculator:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        items = {i["name"]: i["value"] for i in data["items"]}
        if "decel_mps2" not in items:
            raise SpecError("provenance has no decel_mps2: the stop-distance rules were not generated")
        return cls(items["decel_mps2"], items["reaction_time_s"])


def _positive(spec: dict[str, Any], key: str, problems: list[str]) -> float | None:
    value = spec.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        problems.append(f"{key} must be a positive number")
        return None
    return float(value)


def derive(spec: dict[str, Any], *, max_speed_mps: float | None = None,
           assumptions: Assumptions | None = None) -> Derivation:
    a = assumptions or Assumptions()
    if "drivetrain" not in spec:
        raise SpecError("this does not look like a RobotForge robot spec (no 'drivetrain' field); "
                        "pass the spec JSON, not a report or document file")
    drivetrain = str(spec["drivetrain"])
    if drivetrain in UNSUPPORTED:
        raise SpecError(f"drivetrain '{drivetrain}' is not supported yet; supported: {', '.join(SUPPORTED)}")
    if drivetrain not in SUPPORTED:
        raise SpecError(f"unknown drivetrain '{drivetrain}'; supported: {', '.join(SUPPORTED)}")
    problems: list[str] = []
    mass = _positive(spec, "mass_kg", problems)
    length = _positive(spec, "length_m", problems)
    width = _positive(spec, "width_m", problems)
    height = _positive(spec, "height_m", problems)
    if problems:
        raise SpecError("invalid spec: " + "; ".join(problems))
    assert mass and length and width and height
    canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"))
    d = Derivation(str(spec.get("name", "robot")), drivetrain, hashlib.sha256(canonical.encode()).hexdigest())

    def add(name: str, value: float, unit: str, kind: str, basis: str) -> None:
        d.items[name] = Item(name, value, unit, kind, basis)

    def skip(name: str, reason: str) -> None:
        d.not_derived.append({"name": name, "reason": reason})

    for name, value, unit, basis in (
        ("mu", a.mu, "", "tyre-floor friction coefficient (conservative hard floor)"),
        ("usable_torque_fraction", a.usable_torque_fraction, "", "share of stall torque assumed usable"),
        ("brake_margin", a.brake_margin, "", "margin applied to the deceleration estimate"),
        ("reaction_time_s", a.reaction_time_s, "s", "sensing, supervisory loop and actuation delay"),
        ("rest_speed_mps", a.rest_speed_mps, "m/s", "below this the robot counts as not moving"),
        ("max_obs_age_ms", float(a.max_obs_age_ms), "ms", "sensor data older than this is stale"),
    ):
        add(name, float(value), unit, "assumed", basis)

    # Stopping deceleration: limited by motor torque and by tyre friction (both estimates).
    wheel, motor = spec.get("wheel") or {}, spec.get("motor") or {}
    torque, count, diameter = motor.get("stall_torque_nm"), motor.get("count"), wheel.get("diameter_m")
    if not wheel.get("driven", False):
        skip("decel_mps2", "wheels are not marked driven, so motor braking cannot be estimated")
    elif not all(isinstance(v, (int, float)) and v > 0 for v in (torque, count, diameter)):
        skip("decel_mps2", "motor stall_torque_nm, motor count and wheel diameter_m are all needed")
    else:
        radius = float(diameter) / 2.0
        force = a.usable_torque_fraction * float(torque) * float(count) / radius
        a_motor, a_fric = force / mass, a.mu * G
        decel = a.brake_margin * min(a_motor, a_fric)
        add("decel_mps2", decel, "m/s^2", "derived",
            f"{a.brake_margin} x min(motor {a_motor:.2f}, friction {a_fric:.2f}) m/s^2; "
            "assumes stall torque is at the wheel (after any gearbox)")

    # Tip-over: static, level floor, centre of gravity assumed at a fraction of body height.
    cg = height * a.cg_height_fraction
    tip = math.degrees(min(math.atan((width / 2) / cg), math.atan((length / 2) / cg)))
    add("tip_angle_deg", tip, "deg", "derived",
        f"min(atan(half-width/cg), atan(half-length/cg)) with cg = {a.cg_height_fraction} x height")
    add("max_tilt_deg", tip / a.tip_safety_factor, "deg", "derived",
        f"tip angle / {a.tip_safety_factor} (safety factor)")
    add("zone_margin_m", length + a.zone_buffer_m, "m", "derived",
        f"body length {length} m + {a.zone_buffer_m} m buffer")

    # Perception horizon: the robot must be able to stop within a share of its sensing range.
    ranges = [float(s["range_m"]) for s in spec.get("sensors", [])
              if s.get("kind") in RANGE_SENSORS and isinstance(s.get("range_m"), (int, float)) and s["range_m"] > 0]
    decel = d.value("decel_mps2")
    if not ranges:
        skip("sensing_budget_m", "no lidar_2d, depth_camera or ultrasonic sensor with range_m in the spec")
    elif decel is None:
        skip("sensing_budget_m", "needs decel_mps2 (see above)")
    else:
        budget = a.perception_budget_fraction * min(ranges)
        add("sensing_budget_m", budget, "m", "derived",
            f"{a.perception_budget_fraction} x shortest range sensor ({min(ranges)} m)")
        at = decel * a.reaction_time_s
        vmax = -at + math.sqrt(at * at + 2.0 * decel * budget)
        add("max_speed_perception_mps", vmax, "m/s", "derived",
            "upper bound only: the speed from which the robot can still stop within the sensing budget")

    if max_speed_mps is None:
        skip("max_speed_mps", "top speed is not in the spec (no motor speed data); pass --max-speed")
    else:
        add("max_speed_mps", float(max_speed_mps), "m/s", "input", "supplied by you")
        bound = d.value("max_speed_perception_mps")
        if bound is not None and max_speed_mps > bound:
            d.warnings.append(f"max speed {max_speed_mps} m/s exceeds the perception bound {bound:.2f} m/s")
    return d


# ---- writing the profile -----------------------------------------------------------------

_SIGNALS = """signals:
  mode: {type: enum, values: [active, standby, maintenance_hold], max_age_ms: 200}
  speed_mps: {type: float, unit: m/s, max_age_ms: 200}
  cmd_speed_mps: {type: float, unit: m/s, max_age_ms: 200}
  tilt_deg: {type: float, unit: deg, max_age_ms: 200}
  person_zone_active: {type: bool, max_age_ms: 200}
  stop_distance_m: {type: float, unit: m, max_age_ms: 200}
  stop_margin_m: {type: float, unit: m, max_age_ms: 200}
  obs_age_ms: {type: int, unit: ms, max_age_ms: 200}
"""

_LIMIT_NAMES = {  # item name -> limit key used by the rules
    "rest_speed_mps": "rest_speed_mps", "max_obs_age_ms": "max_obs_age_ms", "tip_angle_deg": "tip_angle_deg",
    "max_tilt_deg": "max_tilt_deg", "zone_margin_m": "zone_margin_m", "sensing_budget_m": "sensing_budget_m",
    "max_speed_mps": "max_speed_mps",
    "decel_mps2": "decel_mps2", "reaction_time_s": "reaction_time_s",  # for extractors, not used by rules
}


def _num(x: float) -> str:
    return f"{x:.4g}"


def render_profile(d: Derivation) -> str:
    lines = [
        f"# GENERATED by `nia profile from-spec` from the spec of '{d.robot}' ({d.drivetrain}).",
        f"# Spec fingerprint (sha256): {d.spec_sha256}",
        "# Every limit below is an ESTIMATE for a hard, level floor. Labels: derived (computed from",
        "# the spec), assumed (a stated rule of thumb), input (you supplied it). Details: provenance.json.",
        "# Calibrate on the real machine before relying on any of it. Not a safety validation.",
        f"profile: {_slug(d.robot)}",
        'version: "0.1.0"',
        _SIGNALS.rstrip("\n"),
        "limits:",
    ]
    for key in _LIMIT_NAMES:
        item = d.items.get(key)
        if item:
            lines.append(f"  {_LIMIT_NAMES[key]}: {_num(item.value)}  # {item.kind}: {item.basis}")
    return "\n".join(lines) + "\n"


def _slug(name: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "_" for c in name).strip("_")
    return out or "robot"


def render_rules(d: Derivation) -> str:
    has = d.items.__contains__
    r: list[str] = [
        "# GENERATED by `nia profile from-spec`. Rules whose limits could not be derived are omitted;",
        "# see provenance.json (not_derived). Derived signals (stop_distance_m, stop_margin_m) are",
        "# computed by the extractor with nia.integrations.robotforge.StopCalculator.",
        "- id: RR-MODE-01",
        "  title: Standby must not move",
        "  class: integrity",
        '  when: signals.mode in ["standby", "maintenance_hold"]',
        "  require: signals.speed_mps <= limits.rest_speed_mps",
        "  unknown: violate",
        "  on_violation: [SAFE_STOP, ALERT, RECORD]",
        "- id: RR-OBS-01",
        "  title: Stale sensor data means hold",
        "  class: uncertainty",
        '  when: "true"',
        "  require: signals.obs_age_ms <= limits.max_obs_age_ms",
        "  unknown: violate",
        "  on_violation: [HOLD, ALERT, RECORD]",
        "- id: RR-TILT-01",
        "  title: Tilt beyond the derived limit stops the robot",
        "  class: integrity",
        '  when: "true"',
        "  require: signals.tilt_deg <= limits.max_tilt_deg",
        "  unknown: violate",
        "  on_violation: [SAFE_STOP, ALERT, RECORD]",
        "- id: RR-TIP-01",
        "  title: Reaching the estimated tip angle ends autonomous operation",
        "  class: integrity",
        '  when: "true"',
        "  require: signals.tilt_deg <= limits.tip_angle_deg",
        "  unknown: violate",
        "  on_violation: [HANDOVER, RECORD]",
    ]
    if has("decel_mps2"):
        r += [
            "- id: RR-ZONE-01",
            "  title: Anticipatory keep-out around a person (stop distance from derived deceleration)",
            "  class: envelope",
            "  when: signals.person_zone_active == true",
            "  require: signals.stop_margin_m >= limits.zone_margin_m",
            "  unknown: violate",
            "  on_violation: [HOLD, RECORD]",
        ]
    if has("sensing_budget_m"):
        r += [
            "- id: RR-PERC-01",
            "  title: The robot must be able to stop within its sensing budget",
            "  class: envelope",
            '  when: "true"',
            "  require: signals.stop_distance_m <= limits.sensing_budget_m",
            "  unknown: violate",
            "  on_violation: [HOLD, ALERT, RECORD]",
        ]
    if has("max_speed_mps"):
        r += [
            "- id: RR-SPD-01",
            "  title: Commanded speed above the supplied maximum means hold",
            "  class: envelope",
            '  when: "true"',
            "  require: signals.cmd_speed_mps <= limits.max_speed_mps",
            "  unknown: violate",
            "  on_violation: [HOLD, ALERT, RECORD]",
        ]
    r += ["- id: RR-CMD-01", "  title: Untrusted or excessive command requests are vetoed",
          "  class: authenticity", "  when: commands.pending == true", "  require:",
          '    - commands.source != "untrusted"']
    if has("max_speed_mps"):
        r.append("    - commands.speed_request <= limits.max_speed_mps")
    r += ["  unknown: violate", "  on_violation: [VETO, ALERT, RECORD]"]
    return "\n".join(r) + "\n"


def render_provenance(d: Derivation) -> str:
    return json.dumps({
        "generator": "nia profile from-spec",
        "robot": d.robot, "drivetrain": d.drivetrain, "spec_sha256": d.spec_sha256,
        "caveat": "Estimates for hard, level floors. Not measurements. Not a safety validation. Calibrate.",
        "items": [vars(i) for i in d.items.values()],
        "not_derived": d.not_derived, "warnings": d.warnings,
    }, indent=2) + "\n"


def write_pack(spec: dict[str, Any], out: Path, *, max_speed_mps: float | None = None,
               assumptions: Assumptions | None = None, force: bool = False) -> Derivation:
    d = derive(spec, max_speed_mps=max_speed_mps, assumptions=assumptions)
    names = ("profile.yaml", "rules.yaml", "provenance.json")
    if not force and any((out / n).exists() for n in names):
        raise SpecError(f"{out} already has a generated profile; pass --force to overwrite")
    out.mkdir(parents=True, exist_ok=True)
    (out / "profile.yaml").write_text(render_profile(d), encoding="utf-8", newline="\n")
    (out / "rules.yaml").write_text(render_rules(d), encoding="utf-8", newline="\n")
    (out / "provenance.json").write_text(render_provenance(d), encoding="utf-8", newline="\n")
    return d
