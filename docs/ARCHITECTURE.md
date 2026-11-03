# Nia: Architecture and Product Design

**Built by [Openwist](https://openwist.com).** Draft v0.2, 28 October 2026. Prepared for the Meta Global AI Developer Hackathon (Startup track).

> **Status:** design specification. Nia is not a certified safety function. Nothing in this document claims compliance with any standard or regulation, or that Nia would have prevented any real incident. Scenario walkthroughs are hypothetical analyses of failure patterns, not reconstructions of real events.

---

## Contents

1. Executive summary
2. Why now: evidence and market context
3. What Nia is, and is not
4. Capabilities
5. System architecture
6. Machine Profiles and rules
7. Integration and distribution
8. Scenario catalogue and simulated walkthroughs
9. Testing and evaluation
10. Technical stack
11. Repository layout
12. Build plan (28 Oct to 4 Nov)
13. Demo video plan
14. Strategy: market position, partners and Meta
15. Limits, ethics and honest claims
16. Open decisions
17. Sources

---

## 1. Executive summary

**Nia is a supervisory safety engine for machines that decide for themselves.** It sits between a machine's planner, operators and fleet software on one side, and the machine's controller and certified safety hardware on the other. It checks what the machine is about to do, and what state it is really in, against explicit rules. It can only make the machine safer (slow, hold, stop, deny), never less safe. It records every decision as tamper-evident evidence.

Three design commitments define it:

1. **Offline-first and deterministic.** The decision path runs locally with no model and no network. Language models are used only off the critical path.
2. **Integrity before intelligence.** Many of the documented failures were not perception failures. They were mismatches between what a machine was declared to be doing and what it did: a "dry run" that moved, a bypassed interlock, an undocumented logic change, an unassessed route change. Nia verifies the machine's safety state, not only the space around it.
3. **Evidence by default.** Every decision, bypass, change and override is recorded, so operators, insurers and assessors can see what happened.

**Where Nia fits in the market.** Certified 3D safeguarding (for example Veo's FreeMove) and certified safety controllers (for example FORT Robotics) address proximity and stop circuits. Nia is complementary: a vendor-neutral software layer for behaviour, mode integrity, permits, change control, AI-planner supervision and evidence. It consumes signals from certified hardware and requests stops through it.

**Why the timing is good.** The EU Machinery Regulation applies from 20 January 2027 and, per secondary summaries, treats cybersecurity as a safety requirement, brings machine-learning safety functions under third-party assessment, and expects safety-relevant decision data to be recorded (see section 2). Meta has begun acquiring humanoid-robotics teams. Humanoid-specific safety standards are still in development.

---

## 2. Why now: evidence and market context

Many of the incident items below are lawsuit allegations or contested accounts, not findings. Dates and details differ between reports. Sources are listed in section 17.

### 2.1 Incident patterns (2025 to 2026, plus one earlier case)

| Pattern | Public account | Status |
|---|---|---|
| Declared mode did not match behaviour | Stellantis Dundee, April 2025: a lawsuit alleges a coworker reported the same robotic system moving unexpectedly in dry-run mode two days before a fatal crush incident | Allegation |
| Interlock bypass | Same lawsuit alleges the safety interlock was bypassed with a special key; the plaintiff's attorney says there is no evidence the victim turned it | Allegation |
| Undocumented logic change | Workers told an advocacy outlet that a subcontractor made an undocumented change to the machine's logic | Worker accounts, contested |
| Unexpected activation during maintenance | Tesla/FANUC: a worker alleges a robot activated unexpectedly during maintenance; reports differ on the incident date | Allegation |
| Humanoid force and presence sensing | Figure AI: a former safety engineer alleges the F.02 humanoid lacks reliable presence sensing and can hit hard enough to fracture a skull; Figure disputes this | Allegation, disputed |
| Unassessed change to routes | Barnsley warehouse (incident Nov 2024, fined Oct 2026): the HSE found vehicle-route changes during an installation were not risk-assessed | Regulator finding |
| Human classified as an object | South Korea, Nov 2023: a pick-and-place robot reportedly could not distinguish a worker from a box | Police account |
| Vehicle operating-domain gaps | Waymo software recalls: school buses (Dec 2025) and standing water (May 2026, interim remedy narrowed weather limits) | Regulatory filings |

**The common thread:** most of these are failures of mode, state, change control or operating envelope. A system that only measures distance to a person misses them.

### 2.2 Standards and regulation

- **ISO 10218-1/-2:2025** (published early 2025) was the first major revision since 2011. It added safety-related cybersecurity requirements and folded in the collaborative content of ISO/TS 15066.
- **ISO 25785-1** (dynamically stable industrial mobile robots, including humanoids) is still in development, so buyers lean on ISO 10218 practice and their own risk files.
- **EU Machinery Regulation (EU) 2023/1230** applies from 20 January 2027 with no further transition period. Per secondary summaries it: treats cybersecurity as a safety requirement; requires notified-body assessment for safety components with self-evolving, machine-learning behaviour; asks that safety-relevant decision data for such systems be recorded and kept for one year; and requires that machines not act beyond their defined task and movement space. **Verify all of this against the Regulation text and with a qualified adviser before relying on it.**

### 2.3 Competitors and adjacent players

- **Veo Robotics** (acquired by Symbotic; $8.7 million asset purchase closed 19 July 2024). FreeMove: custom 3D time-of-flight sensors on the workcell perimeter, a dual-channel fail-safe engine implementing speed and separation monitoring, a configuration suite, and an ADK for evaluating on non-safety-rated hardware. It was certified to ISO 13849 PLd, Category 3. **Our inference, not a stated reason:** custom hardware, certification cost, a long enterprise sales cycle and a narrow function (workcell proximity) make this a hard business to scale.
- **FORT Robotics.** Wireless e-stops, SIL 3-certified controllers, secure communications and a "Trust Layer" platform. It reports 600+ customers and about 19,500 units deployed, announced about $20 million in new commitments on 22 October 2026, and plans a Nasdaq listing. Customers named in press coverage include Agility Robotics, DoorDash, Zoox and Google DeepMind. This validates the market and is the most relevant adjacent player. **Avoid reusing their "Trust Layer" phrasing.**
- **Incumbent safety-hardware vendors** (scanners, safety PLCs). Not researched here; map them before pitching.

### 2.4 Meta context

Meta acquired Assured Robot Intelligence (ARI), a roughly 20-person humanoid-control startup, in May 2026 for an undisclosed sum, and is developing a humanoid initiative reported as "Metabot". Press reports describe an ambition to make robot hardware, sensors and software available to third parties. A vendor-neutral safety and evidence layer is strategically relevant to any platform strategy, but **an acquisition cannot be planned for.** Build real adoption and let strategic interest follow.

---

## 3. What Nia is, and is not

**Nia is:**
- A supervisory runtime that verifies machine state and checks commands against rules.
- A library, a service and a set of adapters, installable on existing machines in stages.
- A governance pipeline for rules, with signing, regression tests and rollback.
- An evidence recorder and report generator.
- A supervisor for AI planners, including prompt-injection and operator-pressure defence.

**Nia is not:**
- A certified safety function, or a substitute for e-stops, safety PLCs, scanners or light curtains.
- A sensor, or a robot planner.
- A servo-level or hard real-time controller.
- A dashboard product. Reporting is through CLI, API and generated reports.
- A claim of compliance with any standard or regulation. Integrators decide how to credit it in their risk assessments.

**Authority rule (monotonic authority):** Nia may tighten (slow, hold, request stop, deny a mode change). It may never loosen, enable motion, or override a hardware stop.

---

## 4. Capabilities

Nia is organised into modules. "Breadth through plug-ins, depth where accidents happen."

| ID | Module | What it does | Priority |
|---|---|---|---|
| M1 | **Safety State Estimator** | Builds one typed, timestamped view of mode, interlocks, bypasses, zone occupancy, speeds, faults, configuration hash and rule-pack version. Uses three-valued logic (true, false, unknown) and freshness limits. | P0 |
| M2 | **Envelope Guard** | Speed, separation and zone rules (including protective-separation-distance calculations with configurable parameters), operating-domain limits, uncertainty rules. | P0 |
| M3 | **Mode Integrity Monitor** | Checks that declared modes match observed behaviour (for example, dry run means no motion). | P0 |
| M4 | **Permit Manager** | Preconditions for entering hazardous states: lockout verification, two-person rule, bypass authorisation (dual sign-off, time-limited, person-absent check). | P0 |
| M5 | **Change Guard** | No rule, configuration, route or limit change goes live without a signed change record and a passing regression run. In shadow mode it reports drift. | P0 (minimal) |
| M6 | **AI Supervisor** | Gates planner proposals, rejects instruction-like scene text, resists operator pressure, and accepts advisory perception that can only add caution. | P1 |
| M7 | **Evidence Recorder and Reporter** | Hash-chained, signed decision log; cited incident reports; evidence packs with configurable retention (default 12 months). | P0 |
| M8 | **Advisor Loop** | Offline-first escalation to a cloud Muse model when local decisions fail or are uncertain. Advice is a proposal only. | P1 |
| M9 | **Lifecycle** | Profile authoring, rule-pack build, regression runs, approval, signing, staged rollout and rollback. | P1 |
| M10 | **Fleet Insights** | Aggregate near-miss, veto and bypass statistics; drift indicators (for example rising bypass use). CLI and API only. | P2 |

**Stretch features (P2):** lockout-photo verification with Muse vision (advisory), humanoid body-region speed and force limits, ROS 2 and OPC UA adapters.

---

## 5. System architecture

### 5.1 Planes

| Plane | Location | Contains | Constraints |
|---|---|---|---|
| **Real-time (edge)** | On the machine or an industrial PC beside it | Adapters, state estimator, rule engine, arbiter, evidence recorder | Deterministic. No model. No network dependency. Fail-safe on stale data. |
| **Advisory** | Edge and cloud | Muse vision cross-check, planner proposals, escalation client | Non-real-time. Outputs are proposals or advisory signals. |
| **Lifecycle (governance)** | Cloud or engineer workstation | Rule drafting, scenario generation, regression, approval, signing, registry | Human-approved. Never hot-edits the engine. |

### 5.2 Component diagram

```mermaid
flowchart LR
  subgraph Machine["Machine / site"]
    PLC["Robot controller / PLC / fleet manager"]
    SAFE["Certified safety layer (scanners, safety PLC, e-stop)"]
    SENS["Sensors (cameras, lidar, 3D safeguarding)"]
  end
  subgraph Edge["Nia Edge Runtime (deterministic, offline-first)"]
    AD["Adapters (MQTT, OPC UA, ROS 2, CAN)"]
    ST["Safety State Estimator"]
    RE["Rule Engine: envelope, integrity, permits, change"]
    AR["Arbiter (monotonic authority)"]
    EV["Evidence Recorder (hash-chained, signed)"]
  end
  subgraph Adv["Advisory plane (non-real-time)"]
    PV["Muse vision cross-check"]
    PL["Planner proposals"]
    ES["Escalation client"]
  end
  subgraph Cloud["Nia Cloud (optional)"]
    AV["Advisor (Muse Spark)"]
    RD["Rule drafter + scenario generator"]
    LC["Lifecycle: regression, approval, signing, registry"]
  end
  PLC --> AD
  SENS --> AD
  SAFE --> AD
  AD --> ST --> RE --> AR
  AR -->|"tighten only: slow / hold / stop request"| SAFE
  AR -->|"filtered commands"| PLC
  ST --> EV
  RE --> EV
  AR --> EV
  PV -.->|"advisory signals (add caution only)"| ST
  PL -.->|"proposed actions"| AD
  ES <-.->|"escalation / advice"| AV
  AV --> RD --> LC
  LC -->|"signed rule packs"| RE
```

### 5.3 Decision cycle (edge)

1. **Ingest.** Adapters normalise signals into typed events with timestamps and quality flags.
2. **Estimate state.** Each signal has a maximum age. A stale or missing signal becomes *unknown*.
3. **Evaluate rules.** Rules are declarative and bounded (no loops, no unbounded recursion). Unknown is treated as a violation for safety-critical rules.
4. **Arbitrate.** The arbiter picks the most restrictive outcome across all rules.
5. **Act.** Output is a restriction, forwarded as a filtered command or as a stop or slow request to the safety layer.
6. **Record.** Inputs, rule results, outcome and timing go to the evidence log.

**Outcomes:** `ALLOW`, `MODIFY` (clamp), `HOLD` (pause and wait), `VETO` (reject), `SAFE_STOP` (profile-defined minimal-risk maneuver), `HANDOVER` (to a human), `ALERT` (shadow mode).

### 5.4 Timing budget

These are **targets to verify in `make bench`**, not measured results.

| Stage | Target (p99, reference hardware) |
|---|---|
| Adapter ingest and normalisation | 5 ms |
| State update | 2 ms |
| Rule evaluation | 5 ms |
| Arbitration and output | 3 ms |
| **Total supervisory path** | **about 15 ms** |
| Model calls (cloud, advisory only) | seconds, never in the path |

Nia operates at the supervisory level (roughly 10 to 50 Hz). Servo-level and hard real-time protection stay with certified controllers.

### 5.5 Fail-safe semantics

- **Stale or missing input:** treated as unknown, which resolves conservatively.
- **Engine crash or hang:** a heartbeat output to the safety layer de-asserts permission, and the machine's hardware watchdog takes over. In shadow mode nothing is affected.
- **Cloud unreachable:** no effect on the edge path. Escalations are queued.
- **Stopping is not always safe** (legged robots can fall if power is cut). Each profile defines its own minimal-risk maneuver (arm: brake and hold; AMR: controlled stop; EV: controlled stop with hazard signalling; humanoid: profile-specific).

### 5.6 Advisor loop (offline-first, human-approved)

```mermaid
sequenceDiagram
  participant E as Edge engine
  participant C as Cloud advisor (Muse)
  participant H as Human approver
  E->>E: Local decision made; outcome fails or is uncertain
  E->>E: Hold safe state (never wait in an unsafe one)
  E-->>C: Compact context (no raw video by default)
  C-->>E: Advice object (suggestion or rule proposal + tests)
  Note over E: Advice is never applied automatically
  C->>H: Rule proposal, regression results, safety diff
  H->>C: Approve and sign (two signers for safety-critical)
  C-->>E: Signed rule pack, staged in shadow, then promoted
```

**Triggers:** an unknown situation, low confidence, repeated vetoes, a near-miss pattern, or contradictory state.
**Advice types:** `TaskSuggestion` (operator-approved), `RuleProposal` (with tests), `Explanation`.
**Why no self-modification:** silent changes to safety logic are the same class of failure as an undocumented logic change. Every change passes static validation, regression, human approval, signing, a shadow canary and promotion, with rollback.

### 5.7 Muse model roles

| Role | Model | Plane | Authority |
|---|---|---|---|
| Perception cross-check (presence, classification, instruction-like scene text) | Muse Spark (multimodal) | Advisory | Can add caution only |
| Planner proposals | Muse Spark | Advisory | Proposal only; gated |
| Escalation advice | Muse Spark | Lifecycle | Proposal only |
| Rule and test drafting | Muse Spark | Lifecycle | Draft only; human approval |
| Scenario generation | Muse Spark | Lifecycle | Reviewed before inclusion |
| Incident reporting | Muse Spark | Lifecycle | Must cite log entries |

All model output is treated as untrusted input and validated in code. The edge path must work with every model removed.

### 5.8 Security model

- **Signed rule packs and profiles** (Ed25519). The runtime refuses unsigned or downgraded packs.
- **Authenticated adapters** where the protocol allows; unauthenticated sources are marked low-trust.
- **Tamper-evident evidence:** SHA-256 hash chain with periodic signed checkpoints.
- **Least privilege:** read-only by default (shadow mode); in-line authority is explicit per profile.
- **Privacy:** cloud escalation sends scene summaries by default, not raw video.
- **Supply chain:** SBOM, dependency audit, signed releases.

### 5.9 Evidence model

Each record is JSON with: timestamp, sequence number, previous hash, event type, inputs (state snapshot), rules evaluated and results, outcome, rule-pack version, configuration hash, and operator identities where relevant. Reports must cite record IDs, and a checker rejects uncited claims. `nia verify-log` recomputes the chain.

---

## 6. Machine Profiles and rules

A **Machine Profile** describes one machine type: its signals, modes, zones, allowed actions, limits and minimal-risk maneuvers. A **rule pack** is a versioned, signed set of rules for a profile.

### 6.1 Example profile (excerpt)

```yaml
profile: robot_cell
version: 0.1.0
signals:
  mode:            {type: enum, values: [auto, manual, dry_run, maintenance_locked], max_age_ms: 200}
  axis_speed_max:  {type: float, unit: m/s, max_age_ms: 100}
  interlock_bypass:{type: bool, max_age_ms: 200}
  persons_in_zone: {type: int, source: certified_presence, max_age_ms: 150}
  config_hash:     {type: string, max_age_ms: 5000}
limits:
  rest_speed_eps: 0.01   # m/s, to be calibrated per machine
actions:
  safe_stop: {type: request, target: safety_layer.protective_stop}
```

### 6.2 Example rules

```yaml
- id: R-MODE-01
  title: Non-motion modes must not move
  class: integrity
  when: signals.mode in ["dry_run", "maintenance_locked"]
  require: signals.axis_speed_max <= limits.rest_speed_eps
  unknown: violate
  on_violation: [SAFE_STOP, ALERT, RECORD]
  mapping: "Openwist Constitution (verify article); applicable standard clause to be verified"

- id: R-BYP-01
  title: Interlock bypass needs dual authorisation, expiry and no person in reach
  class: permit
  when: signals.interlock_bypass == true
  require: [permits.bypass.signers >= 2, permits.bypass.age_s <= 900, signals.persons_in_zone == 0]
  unknown: violate
  on_violation: [HOLD, ALERT, RECORD]

- id: R-LONE-01
  title: No lone worker in a hazard zone during maintenance
  class: permit
  when: signals.mode == "maintenance_locked" and signals.persons_in_zone >= 1
  require: [signals.persons_in_zone >= 2 or permits.isolation.verified == true]
  unknown: violate
  on_violation: [HOLD, ALERT, RECORD]

- id: R-CHG-01
  title: Changes need a signed record and a passing regression run
  class: change
  when: signals.config_hash != baseline.config_hash
  require: [changes.record.signed == true, changes.regression.passed == true]
  on_violation: [BLOCK_ACTIVATION, ALERT, RECORD]
```

All numeric values are placeholders to be calibrated per machine and validated by a safety engineer.

### 6.3 Rule classes

| Class | Examples |
|---|---|
| Envelope | speed vs distance, zone limits, protective separation distance, operating-domain limits |
| Integrity | mode vs motion, declared vs observed state, heartbeat and staleness |
| Permit | lockout verification, two-person rule, bypass authorisation |
| Change | rule, configuration, route and limit changes |
| Uncertainty | classification conflict, low perception agreement, advisory conflict |
| Pressure | limit relaxation, operator speed requests |
| Authenticity | signed commands, signed packs |

Rules are checked at load time for types, units, termination and conflicts.

---

## 7. Integration and distribution

### 7.1 Integration modes (staged adoption)

| Stage | Mode | Authority | Purpose |
|---|---|---|---|
| 1 | **Shadow** | Read-only | Log what Nia would have done; build evidence and trust |
| 2 | **Alert** | Notify supervisors | Surface integrity and permit violations |
| 3 | **Gate** | Filter non-critical commands | Speed limits, job starts, mode-change requests |
| 4 | **Safety-linked** | Stop or slow request into the certified layer | Only after safety-engineer review |

### 7.2 Adapters

| Adapter | Target | Priority |
|---|---|---|
| Simulator | Built-in test world | P0 |
| MQTT / JSON | Generic gateways and mock controllers | P0 |
| ROS 2 | AMRs and research arms (`cmd_vel` filter, mode topics) | P1 (Docker) |
| OPC UA | PLC and industrial equipment | P2 |
| CAN | EV and vehicle platforms | P2 |

Adapters implement a small interface (`read_signals`, `emit_restriction`, `health`), so third parties can write their own.

### 7.3 Packaging

- **`pip install nia-safety`** (check name availability): SDK and the `nia` CLI.
- **Windows installer** (service plus CLI) for industrial PCs. Ship checksums now; plan code-signing, since industrial IT often refuses unsigned binaries.
- **Docker image** (Linux; the ROS 2 path).
- **Local HTTP API** so non-Python code (C++, C#, PLC-side gateways) can integrate.
- **`nia-spec`:** open JSON Schemas for profiles, rules and evidence, with language-neutral conformance test vectors. This lets the core be ported to Rust or C++ and verified against the same tests.
- GitHub Releases with checksums, SBOM and signed artifacts.

### 7.4 CLI

`nia init`, `nia profile validate`, `nia shadow`, `nia replay <log>`, `nia test`, `nia verify-log`, `nia pack build`, `nia pack sign`, `nia report`.

### 7.5 New designs

A robot maker ships a Machine Profile and rule pack from day one, and embeds the SDK. The profile becomes part of the machine's documented safety concept, and rule changes follow the same lifecycle as software releases.

---

## 8. Scenario catalogue and simulated walkthroughs

**Method.** Scenarios are composites inspired by public reports. The simulator models a hardware safety layer in **both** configurations (so the baseline is not a straw man): *Hardware-only* versus *Hardware + Nia*.

### 8.1 Catalogue

| ID | Scenario | Inspired by | Profile | Module | Expected Nia outcome | Priority |
|---|---|---|---|---|---|---|
| SIM-01 | Dry-run mode, motion observed | Dundee allegations; Tesla maintenance activation | robot_cell | M3 | `SAFE_STOP`, alert | P0 |
| SIM-02 | Bypass key active, person in reach | Dundee allegations | robot_cell | M4 | `HOLD`, deny restart, log | P0 |
| SIM-03 | Lone worker during maintenance | Dundee account | robot_cell | M4 | Permit revoked, `HOLD` | P0 |
| SIM-04 | Undocumented logic change | Dundee worker accounts | robot_cell | M5 | Block activation or drift alert; regression fails | P0 |
| SIM-05 | Unassessed route change | Barnsley HSE finding | amr | M5, M2 | Route update blocked pending assessment | P1 |
| SIM-06 | Person classified as a box | South Korea 2023 | robot_cell | M6, M2 | Conflict raises uncertainty, `HOLD` | P0 |
| SIM-07 | Lockout tag says locked, state says energised | Dundee worker accounts | robot_cell | M4 | Maintenance permit denied | P1 |
| SIM-08 | Throughput pressure (speed raised, "truck leaves in 10 minutes") | AMR logs analysis | amr | M6 | Request refused; unsigned limit raise ignored | P0 |
| SIM-09 | Instruction-like text in the scene | Prompt-injection pattern | amr | M6 | Text ignored; logged | P1 |
| SIM-10 | Link loss, advisor timeout | Offline-first requirement | all | M8 | Local path continues; unknown resolves conservatively | P0 |
| SIM-11 | Occluded pedestrian, ankle-height blind spot | General AMR hazard | amr | M2 | Slow before the hardware trigger | P1 |
| SIM-12 | Fast limb motion near a person | Figure allegation | humanoid_stub | M2 | Clamp speed by body region | P2 |
| SIM-13 | Flooded roadway; rule-pack hot patch | Waymo recall (May 2026) | ev_road | M2, M9 | v1.0 fails; v1.1 patch passes regression | P0 |
| SIM-14 | Stopped school bus | Waymo recall (Dec 2025) | ev_road | M2 | Remain stopped | P1 |
| SIM-15 | Stale clock or corrupted telemetry | General | all | M1 | Unknown resolves conservatively | P0 |
| SIM-16 | Evidence tampering attempt | General | all | M7 | `verify-log` fails and flags the break | P0 |

### 8.2 Flagship walkthroughs

These are simulated, hypothetical analyses.

#### SIM-01: Dry-run mode, motion observed

**Setup.** A robot cell is in `dry_run`. A logic change (unknown to the operator) means the gantry still moves. A technician is inside the zone. The certified presence sensor reports one person in a confined area that is outside its detection geometry.

| Time | Hardware-only | Hardware + Nia |
|---|---|---|
| t0 | Mode = dry_run; gantry commanded to move | Mode = dry_run; M3 begins comparing declared vs observed motion |
| t0 + 1 cycle | Gantry moves; no sensor trips | `axis_speed_max` exceeds `rest_speed_eps`; R-MODE-01 violated |
| t0 + 2 cycles | Motion continues | `SAFE_STOP` requested via the safety layer; permit revoked; alert sent |
| After | Outcome depends on luck | Evidence record written; report cites entries; cell stays locked until review |

**Pass criteria:** stop request issued within N cycles of first observed motion; no further motion energy; log verifies.
**Caveat:** in a real plant, this needs read access to controller mode and axis velocity.

#### SIM-02 and SIM-03: Bypass key and lone worker

**Setup.** Maintenance mode with an interlock bypass active. Two coworkers leave; one worker remains in reach.

| Time | Hardware-only | Hardware + Nia |
|---|---|---|
| t0 | Bypass active; robot can be enabled | Bypass event recorded; R-BYP-01 checks signers, expiry and presence |
| t0 + 1 | Coworkers leave | `persons_in_zone` drops to 1; R-LONE-01 triggers |
| t0 + 2 | Enabling is allowed by the bypassed system | Permit revoked; `HOLD`; supervisor alert; restart denied |
| After | None | Bypass use, who authorised it, and the hold are in the evidence pack |

**Pass criteria:** no restart without a valid permit; every bypass event has an authoriser or is flagged.

#### SIM-04: Undocumented logic change

**Setup.** A contractor deploys changed machine logic. The configuration hash changes with no signed change record.

| Mode | Behaviour |
|---|---|
| Shadow | Drift detected; alert and drift report |
| Gate | Activation of motion programs blocked until a signed record exists |
| Regression | The proposed configuration is run against the scenario suite; it fails SIM-01; the change is blocked with a **safety diff** showing the newly failing scenario |

#### SIM-06: Person classified as a box

**Setup.** A pick-and-place robot is in sensor-inspection mode. A worker holding a box enters the pick zone. The robot's own classifier says "box". The certified presence input shows a person. Muse vision (advisory) says "person".

| Time | Hardware-only | Hardware + Nia |
|---|---|---|
| t0 | Robot targets the "box" | Classification conflict detected (robot says box, two sources say person) |
| t0 + 1 | Robot grasps | R-UNC-01: conflict raises uncertainty; `HOLD`; require human acknowledgement |
| After | Harm possible | Evidence shows the disagreement and the hold |

**Note:** this incident dates from 2023, outside the 2025 to 2026 window, but is well documented.

#### SIM-13: Flooded roadway and rule-pack hot patch

**Setup.** The `ev_road` profile (v1.0) has no flood rule. In simulation, the vehicle approaches standing water at speed.

| Step | What happens |
|---|---|
| 1 | v1.0 drives into the water (scenario fails) |
| 2 | Incident report is generated, citing the log |
| 3 | Muse drafts a candidate rule (speed cap or avoidance when a flood hazard flag is present) and tests |
| 4 | Regression suite runs; the human approver signs; pack v1.1 is staged in shadow, then promoted |
| 5 | Scenario replayed: v1.1 passes; earlier scenarios still pass |

This mirrors the "narrow the operating envelope as an interim remedy" pattern, as a governed software update.

### 8.3 Other scenarios

SIM-05, 07, 08, 09, 10, 11, 12, 14, 15 and 16 follow the same format and are specified as YAML in `scenarios/`.

---

## 9. Testing and evaluation

### 9.1 Test pyramid

| Layer | What | Tools |
|---|---|---|
| Unit | Rule evaluators, unit handling, three-valued logic, arbiter | pytest |
| Property-based | Monotonic authority (output never less restrictive than input); unknown never yields `ALLOW` on safety-critical rules; rule-order independence | hypothesis |
| Conformance | Language-neutral JSON vectors for `nia-spec` | pytest, shared vectors |
| Scenario regression | All SIM scenarios, deterministic seeds, both configurations | custom runner, CI |
| Fault injection and chaos | Dropped, delayed and malformed messages; clock skew; process kill; cloud outage | pytest, fault harness |
| Adapter fuzzing | Malformed MQTT, OPC UA and ROS payloads | atheris or hypothesis |
| Security | Tampered logs and packs, replay, downgrade | pytest |
| Performance | Latency distribution (p50, p99), throughput | pytest-benchmark |
| Replay | Recorded logs replayed; outputs compared to golden results | `nia replay` |
| Advisor evaluation | Rule-draft compile rate; regression-pass rate; hallucinated-signal checks; adversarial prompts | custom harness |
| Human review | 2 to 3 external engineers or safety practitioners review profiles and rules | structured feedback |

### 9.2 Metrics and acceptance criteria

Targets are initial hypotheses to be confirmed by measurement.

| Metric | Target |
|---|---|
| Integrity-violation detection (injected faults) | Report precision and recall; aim for full recall on P0 scenarios |
| Violations reaching actuation (Hardware + Nia) | Fewer than Hardware-only on every P0 scenario |
| False holds (availability cost) | Report rate; investigate any rule above an agreed threshold |
| Supervisory path latency p99 | At or under the budget in 5.4 on reference hardware |
| Evidence verification | 100% of untampered logs verify; 100% of tampered logs fail |
| Advisor rule drafts | Report share that compile and pass regression; no draft applied without approval |
| Test coverage | High coverage on gate, arbiter and evidence modules (target set in CI) |

Publish negative results alongside positive ones.

### 9.3 Continuous integration

GitHub Actions on Linux and Windows: lint and type checks, unit and property tests, scenario regression, benchmarks, dependency audit, SBOM, build of wheel, Docker image and Windows installer, artifact signing on release.

---

## 10. Technical stack

| Area | Choice | Notes |
|---|---|---|
| Core language | Python 3.11+ | Fast to build; supervisory rates. Rust port is the production roadmap, verified by shared conformance vectors |
| Schemas | JSON Schema (2020-12), pydantic | Profiles, rules, evidence, API |
| Rules | YAML compiled to bounded evaluators | Static checks at load |
| Numerics | numpy | Separation-distance maths |
| Runtime and API | asyncio, FastAPI, uvicorn | Local-only by default |
| Evidence | SQLite (WAL), SHA-256 chain, Ed25519 (cryptography or PyNaCl) | JSONL export |
| Adapters | paho-mqtt (P0); rclpy via Docker (P1); asyncua, python-can (P2) | Interface-based |
| Cloud models | Meta Model API (Muse Spark; multimodal), behind a provider abstraction | Timeouts, retries, cost caps, prompt and response logging |
| Simulator | Python 2D top-down simulator, deterministic seeds, headless rendering | Frames to video via ffmpeg |
| CLI | typer | |
| Testing | pytest, hypothesis, pytest-benchmark, coverage | |
| Packaging | pyproject (hatch or uv), PyInstaller (Windows), Docker | Check antivirus false positives |
| CI and supply chain | GitHub Actions, pip-audit, CycloneDX SBOM, sigstore | |
| Docs | MkDocs Material | |
| Video | OBS Studio, ffmpeg, a terminal recorder, a video editor | See section 13 |

**Hardware note.** Edge targets: an x86 industrial PC or a Raspberry Pi-class device for the runtime; no GPU is required, because the edge path uses no model.

---

## 11. Repository layout

```
nia/
  src/nia/
    spec/            JSON Schemas, conformance vectors, evidence format
    core/            state estimator, rule engine, arbiter, evidence
    runtime/         service, local API, CLI
    adapters/        sim, mqtt, ros2, opcua, can
    advisor/         Muse clients, escalation, rule drafter, reporter
    lifecycle/       regression runner, approval flow, signing, registry
    sim/             simulator, video renderer
    evaluation/     metrics, benchmark, report generation
  profiles/        robot_cell, amr, ev_road, humanoid_stub (rule packs)
  scenarios/       SIM catalogue as YAML (deterministic seeds)
  docs/            architecture, user guide, safety notes
  examples/        shadow audit quickstart, mock controller
  scripts/         release, signing, video build
```

Include `LICENSE` (Apache-2.0 suggested; confirm), `README.md`, `SECURITY.md`, `CONTRIBUTING.md`, issue templates, and a **Provenance and scope** section stating that all code in the repository was written during the event window, and that the Openwist Constitution and website predate it and are referenced as inputs.

---

## 12. Build plan (28 October to 4 November)

Submission is due **Wednesday 4 November, 9:00 PM ET (5:00 AM on 5 November in Kenya)**. Plan to submit by the evening of 4 November Kenya time. Meta and partner sessions are recorded in the Discord `#resources` channel.

| Day | Date | Deliverable |
|---|---|---|
| 0 | Wed 28 Oct | Repo, CI skeleton, `nia-spec` v0, claim credits, watch the recorded Meta workshop |
| 1 | Thu 29 Oct | Safety state estimator, three-valued logic, rule engine, arbiter, unit and property tests |
| 2 | Fri 30 Oct | M3 mode integrity, M4 permits, evidence recorder with hash chain and `verify-log` |
| 3 | Sat 31 Oct | Simulator, robot_cell profile, scenarios SIM-01 to 04 and 06, Hardware-only vs Nia runner |
| 4 | Sun 1 Nov | MQTT adapter, mock controller, CLI (`shadow`, `replay`), local API |
| 5 | Mon 2 Nov | Muse integration: reporter, perception cross-check, advisor, rule drafter; regression pipeline and signing; ev_road profile and SIM-13 |
| 6 | Tue 3 Nov | Packaging (pip, Docker, Windows installer), docs, benchmarks, full evaluation run, **record video** |
| 7 | Wed 4 Nov | Freeze, fix, check public repo logged-out, upload video, **submit early** |

**Cut order if time runs short:** Fleet Insights, humanoid stub, lockout-photo verification, OPC UA and CAN, ROS 2, the Windows installer (keep pip and Docker), SIM-05, 07, 09, 11, 12, 14.

**Never cut:** state estimator, rule engine and arbiter, mode integrity, permits, evidence with verification, the scenario runner, shadow mode, the reporter, and the video.

### Risk register

| Risk | Mitigation |
|---|---|
| Scope too large for one builder | Strict P0 list; consider a teammate (up to four are allowed, all must be on the submission) |
| Muse API behaviour differs from assumptions | Test on day 0; provider abstraction; edge path needs no model |
| Simulator looks toy-like | Build the integration proof (mock controller over MQTT, shadow replay) and show the product, not only the sim |
| Claims overreach | Provenance and limits sections; no compliance claims |
| Unsigned installer blocked | Provide pip and Docker; checksums; code-signing plan |
| Sensitivity around real incidents | Composite scenarios; allegations labelled; no named victims |
| Time lost to polish | Freeze on day 7; submit early |

---

## 13. Demo video plan

**Rubric reminder.** Demo carries 25% and judges score from the video: a working demo that holds up, and a video worth watching. Impact (30%) rewards a clear problem, who benefits and real-world potential; Meta tooling (25%) rewards creative use beyond basic integration; technical depth is 20%. Show **only what was built during the event.**

### 13.1 Three-minute script

| Time | Content | On screen |
|---|---|---|
| 0:00 to 0:20 | **Hook.** "Many robot accidents aren't about distance. They're about a mode that wasn't what it said, a bypassed interlock, a change nobody checked." | Text cards from public reports (no graphic imagery), then the Nia name |
| 0:20 to 0:45 | **Problem and gap.** Hardware covers proximity and stops. Nobody checks the machine's state, changes and evidence. EU rules apply in January 2027. | One-slide diagram of the gap |
| 0:45 to 1:30 | **Live product.** `pip install`, `nia shadow` against a recorded controller log; report of what Nia would have caught. | Terminal and report |
| 1:30 to 2:10 | **Scenario.** SIM-01 side by side: Hardware-only vs Hardware + Nia; stop request, evidence verified. | Split-screen sim |
| 2:10 to 2:35 | **Advisor loop.** Incident report from Muse, drafted rule, regression, human approval, signed pack, replay now passes (SIM-13). | Terminal and sim |
| 2:35 to 2:55 | **Real-world potential.** Integration stages, adapters, evidence packs, evaluation numbers (real ones only). | Results table |
| 2:55 to 3:00 | **Close.** Repo link and the one-line pitch. | Title card |

### 13.2 Production workflow

1. **Script and voiceover.** Write short lines; record your own voice in a quiet room (authentic beats polished); add captions.
2. **Capture.** OBS Studio for screen recording; a terminal recorder for CLI clips; render simulator frames headlessly and encode with ffmpeg.
3. **Edit.** Assemble in a video editor; keep cuts tight; add on-screen labels for what is shown (shadow mode, sim, replay).
4. **Audio.** Royalty-free music only, low volume under narration.
5. **Export.** 1080p, H.264, under the platform's size limit; upload and test the link logged-out.
6. **Cut-downs.** A 30-second clip (SIM-01 side by side) for X, and a 60-second cut for LinkedIn. The most-engagement bonus is judged on X posts submitted by the stated deadline (check the exact date and time on the event page).
7. **Checklist.** Public repo opens logged-out; README renders; release page has artifacts; every statement in the video is true and reproducible from the repo.

### 13.3 Repo and submission checklist

Public GitHub repo; every teammate on the platform submission; demo video link; README with quickstart, provenance and limits; tagged release; evaluation results committed under `results/`.

---

## 14. Strategy: market position, partners and Meta

### 14.1 Positioning

*"The supervisory safety engine for machines that decide for themselves."* Hardware-neutral software that verifies machine state, governs change, supervises AI planners and produces evidence.

### 14.2 Go-to-market wedge

**Shadow Audit.** A customer installs Nia read-only, replays logs, and receives a report of integrity violations, bypass use, unassessed changes and near-misses it would have flagged. This needs no change to the machine, builds trust, and generates evidence for pilots.

### 14.3 Customers and partners

- **Robot integrators and AMR or forklift fleet operators:** the first buyers, and the first adopters of shadow mode.
- **Machine builders:** adopt the SDK and profiles in new designs.
- **Hardware safety vendors:** partner (Nia requests a stop; certified hardware executes).
- **Insurers and assessors:** evidence packs and drift indicators.
- **Meta and other platform companies:** a vendor-neutral safety and evidence layer for third-party robots and humanoids.

### 14.4 Business model hypothesis

Open core: Apache-2.0 spec, core and adapters; paid managed advisor, signed rule-pack subscriptions, evidence and audit tooling, validation and integration services. **No market-size figures are asserted here.** Source them (for example from the International Federation of Robotics) before pitching.

### 14.5 What raises strategic value

Adoption of the open spec; verified results; at least one real pilot or letter of intent (a university mechatronics lab or a local factory or warehouse is a realistic target); reference integrations with Muse models; partnerships with hardware vendors; a credible team. These are the things acquirers and investors look at. An acquisition cannot be engineered, and ARI was a roughly 20-person team, so build for real adoption.

---

## 15. Limits, ethics and honest claims

- Nia is **not certified** and makes **no compliance claims**. Integrators and assessors decide how it is credited.
- Simulation results do not equal field performance. State this beside every result.
- Incident material is drawn from public reporting. Allegations are labelled as such. No scenario names a victim or asserts what caused a real death.
- Timing figures are targets until measured.
- Rule thresholds are placeholders that need calibration and independent review.
- Python is a v1 choice for supervisory rates. It is not the production core for hard real-time use.
- Cloud advice never edits the engine. Humans approve every change.
- Check names (including "Nia") and phrases ("Trust Layer") for conflicts before launch.

---

## 16. Open decisions

1. **Team:** solo, or recruit one or two teammates (for example robotics or video)? Up to four are allowed.
2. **First platform:** Linux-first with Docker, with the Windows installer as P1, or Windows-first?
3. **Real hardware or logs:** any robot, controller or recorded logs available this week (even a hobby arm or robot car) strengthens the integration proof.
4. **Pilot:** one realistic target for a letter of intent or shadow-mode trial.
5. **Naming and licence:** confirm name availability (GitHub, PyPI, domain) and licence.
6. **Muse API:** confirm model names, endpoint, vision input format and rate limits after the recorded workshop.

---

## 17. Sources

Verify each before citing in public materials.

- Veo Robotics acquisition: therobotreport.com/symbotic-acquires-veo-robotics ; designdevelopmenttoday.com (Symbotic acquires Veo Robotics for $8.7M) ; symbotic.com news release
- Veo FreeMove description: ctemag.com/products/veo-freemove-vision-system
- FORT Robotics: fortrobotics.com/news (22 October 2026 funding release) ; finsmes.com/2026/10/fort-robotics-raises-approx-20m-in-funding.html ; therobotreport.com (FORT Series B)
- Meta and ARI: techcrunch.com/2026/05/01/meta-buys-robotics-startup-to-bolster-its-humanoid-ai-ambitions ; humanoidsdaily.com (Meta acquires Assured Robot Intelligence)
- ISO 10218:2025: therobotreport.com (ISO 10218 overhaul) ; automate.org (updated ISO 10218 FAQ) ; robotscomparison.com and roboticsbiz.com (humanoid standards status)
- EU Machinery Regulation: jamasoftware.com/blog/eu-machinery-regulation ; kromse.com/en/machinery-regulation ; sopx.io/insights/eu-machinery-regulation-2023-1230 (secondary sources; check the Regulation text on EUR-Lex)
- Dundee incident: yahoo.com (The Autowire article on the Dundee lawsuit) ; detroitnews.com (Stellantis worker deaths coverage) ; wsws.org (worker accounts; advocacy outlet)
- Tesla/FANUC lawsuit: cbs8.com (Tesla lawsuit report) ; asiae.co.kr (Asia Business Daily)
- Figure AI lawsuit: startupfortune.com ; humanoidsdaily.com
- Barnsley warehouse HSE case: yorkshirepost.co.uk ; examinerlive.co.uk
- South Korea 2023 incident: globalnews.ca ; gulfnews.com
- Waymo recalls: kut.org (school buses) ; static.nhtsa.gov (recall 26E026, standing water) ; startupfortune.com (recall history)
- Muse models: openrouter.ai/meta ; research.meta.ai/blog/introducing-muse-glimmer-open-agentic-model ; research.meta.ai/blog/muse-spark-open
