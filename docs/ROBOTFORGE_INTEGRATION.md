# RobotForge to Nia: from a validated design to run-time limits

[RobotForge](https://github.com/) is a design-time tool (Apache-2.0, by its own authors) that turns a robot description into a validated spec, a URDF and a simulated twin. Nia is a run-time safety layer. The two meet at one point: **a validated spec contains the physics that Nia's limits should come from.** `nia profile from-spec` reads the documented JSON shape of a RobotForge spec and writes a Nia profile whose limits are derived, not guessed. No RobotForge code is included or imported; we read a JSON format.

```text
RobotForge (design)  --spec.json-->  nia profile from-spec  --profile + rules + provenance-->  Nia (run time)
  validated physics                    derived limits, each labelled                            enforcement + evidence
```

## Use

```powershell
nia profile from-spec examples/robotforge/rover.json --out profiles/example_rover --max-speed 1.0
nia lint profiles/example_rover        # planned (roadmap), not yet available
```

Outputs: `profile.yaml`, `rules.yaml`, `provenance.json` (every number with its label and basis, the spec's SHA-256 fingerprint, what could not be derived).

## Honesty rules

- Every number is **derived** (computed from the spec), **assumed** (a stated rule of thumb you can override) or **input** (you supplied it).
- A limit that cannot be derived is **not generated**. It is listed under `not_derived` with the reason, and the rules that depend on it are omitted. (Same spirit as RobotForge's CHECKED and NOT CHECKED reporting.)
- All values are first-order estimates for hard, level floors. They are **not measurements and not a safety validation.** Calibrate on the real machine.

## Mapping (wheeled ground robots: differential, skid_steer, ackermann, mecanum)

| Spec fields | Nia limit | How | Label |
|---|---|---|---|
| `wheel.diameter_m`, `wheel.driven`, `motor.stall_torque_nm`, `motor.count`, `mass_kg` | `decel_mps2` (braking deceleration) | 0.7 x min(motor-limited, friction-limited); motor force = usable torque fraction (0.4) x stall torque x count / wheel radius; friction = mu (0.4) x g | derived, with assumed mu, fraction, margin |
| `length_m`, `width_m`, `height_m` | `tip_angle_deg` | static tip-over, centre of gravity assumed at half the body height | derived, with assumed CG |
| same | `max_tilt_deg` | tip angle / 2 | derived |
| `length_m` | `zone_margin_m` | body length + 0.3 m buffer | derived, with assumed buffer |
| `sensors[]` of kind `lidar_2d`, `depth_camera`, `ultrasonic` with `range_m`; `decel_mps2` | `sensing_budget_m`, and an informational `max_speed_perception_mps` | stop within half of the shortest sensing range | derived |
| (not in the spec) | `max_speed_mps` | **you supply it** with `--max-speed`; otherwise the speed rules are omitted | input |
| (not in the spec) | `reaction_time_s`, `rest_speed_mps`, `max_obs_age_ms` | stated defaults | assumed |

Rules generated: `RR-MODE-01` (standby must not move), `RR-OBS-01` (stale data), `RR-TILT-01` and `RR-TIP-01` (tilt), `RR-ZONE-01` (anticipatory keep-out, needs `decel_mps2`), `RR-PERC-01` (stop within the sensing budget, needs a range sensor and `decel_mps2`), `RR-SPD-01` (needs `--max-speed`), `RR-CMD-01` (untrusted or excessive commands). Derived signals `stop_distance_m` and `stop_margin_m` are computed in your extractor with `nia.integrations.robotforge.StopCalculator.from_provenance(...)`.

## Tested against RobotForge's own example files

Run against the 17 JSON files in RobotForge's `examples/` folder: 7 wheeled specs convert (a differential rover, skid-steer rovers and TurtleBot-class robots), 8 are rejected with a clear message (humanoids, quadrupeds, multirotors and an arm are not supported yet), and 2 are reports, not specs. In 6 of the 7, the stopping deceleration comes out friction-limited, so it is set mostly by the assumed friction coefficient: treat it as the first thing to calibrate. One wheeled spec lacks motor torque, so its stopping-distance rules are omitted and reported.

## What it does not do

No legged robots, tracked robots, multirotors or arms yet (a clear error says so). No dynamics, slopes, wet floors, payload changes or wear. No check that the spec itself is valid: run RobotForge's own validation first. Estimates are not a substitute for calibration, and the first real run should compare the derived stopping distance with the measured one.

## Next steps (not built)

1. `nia lint` to check a generated or hand-written profile.
2. Compare derived and measured stopping distance in a shadow run and write the difference back as a calibrated value.
3. Legged robots from RobotForge's static-stability data.
4. The reverse loop: Nia's evidence (for example repeated holds near a geofence) suggests a design change back in the design tool.

## Attribution

RobotForge is by its own authors and is licensed Apache-2.0; see its repository. Nia is not affiliated with or endorsed by RobotForge or its authors. If you publish results that use this bridge, cite RobotForge as the source of the spec.
