# Scale pathway: from a Gym wrapper to a safety layer for open robot platforms

Status of every item is stated plainly: **built** (in this repository and tested), **designed** (specified, not built), or **roadmap** (an intention). We are not affiliated with Meta; nothing here is an endorsement or a commitment by anyone else.

## The thesis

Learned robot controllers (humanoid foundation models, vision-language-action policies) are becoming platforms that third parties build products on. Public reporting says Meta wants to do for humanoid robots what Android did for phones. An open ecosystem of robot "brains" needs a vendor-neutral layer that sits above any brain and below certified hardware: one that checks the machine's real state, governs commands and changes, supervises the policy, and leaves evidence anyone can verify. Nia is built to be that layer, and it is designed so a platform team, an integrator or an assessor can inspect, extend and test it.

## What is built today

| Capability | Status |
|---|---|
| Deterministic rule engine, three-valued logic, tighten-only arbiter | Built, tested |
| Gymnasium-style wrapper (shadow, enforce, off) with command veto, latching, hysteresis, fail-closed extraction | Built, tested on a toy environment and a fake humanoid |
| Hash-chained, signed evidence log and `nia verify-log` | Built, tested (edit, delete, reorder, truncate, wrong key, re-chained forgery) |
| Scenario engine, three-configuration experiments, bootstrap statistics, pre-registered pass criteria | Built, tested |
| Real-run evidence videos from traces | Built, tested |
| Muse advisor: cited incident reports (checker rejects uncited claims), rule proposals, regression that blocks harmful proposals | Built, tested with a fake client |
| Meta Motivo example | Written from the public README; logic tested against a fake humanoid; **not yet run on the real model** |

## Integration surface (how others plug in)

1. **Policy adapter**: anything with `reset` and `step` (Gymnasium, LeRobot environments, a thin shim over a ROS 2 node or a vendor SDK). Built: Gymnasium-style wrapper.
2. **Extractor**: one small class that turns raw state into the signals a profile declares. This is the only environment-specific code. Built: toy and Motivo examples.
3. **Fallback**: the integrator's safe action (hold position, stand, controlled stop). Built.
4. **Machine Profile and rule pack**: YAML with signals, limits and rules; loaded with safe parsing that rejects duplicate keys. Built. The JSON Schemas are exported from the models (`nia.spec`).
5. **Evidence format**: JSON Lines hash chain with Ed25519 checkpoints; any party can verify it with the public key. Built.
6. **Rule governance**: proposals go to an outbox, are regression-tested against the pre-registered scenario suite, and need human approval. Built (proposal parsing, regression, blocking). Signing of rule packs and staged rollout are designed, not built.

## Roadmap

**Next 30 days (designed)**
- ROS 2 adapter (a `cmd_vel` and mode-topic filter) and a read-only OPC UA adapter for shadow audits.
- A compiled core (Rust or C++) verified against shared conformance vectors exported from the Python reference, so supervisory-rate timing is predictable.
- LeRobot examples (simulated arm tasks) through the same wrapper; more profiles (mobile robot, arm, EV).
- Signed rule packs with staged rollout and rollback.
- Windows installer with checksums and code-signing.

**3 to 6 months (roadmap)**
- Shadow-mode audits with integrators: install read-only, replay logs, report what Nia would have flagged.
- Evidence packs that map decision records to the record-keeping and change-control expectations in regulation such as the EU Machinery Regulation (applies from 20 January 2027; verify the text and take qualified advice; Nia makes no compliance claims).
- Stop-request integration with certified safety hardware vendors (Nia requests; certified hardware executes).
- Managed advisor service and fleet analytics.

## Contributing

- Add a profile: copy `profiles/toy`, declare signals and limits, write rules, add tests like `tests/test_humanoid_profile.py`.
- Add an adapter or extractor: see `src/nia/adapters/gym_wrapper.py` (the `Extractor` and `FallbackPolicy` protocols) and `examples/motivo`.
- Add a scenario: copy a file in `scenarios/toy`, set pass criteria **before** running held-out seeds (`docs/EXPERIMENT_PROTOCOL.md`).
- Rules of the road: tests first; no model in the real-time path; never relax a rule to make a scenario pass; report failures.

## Commercial direction (hypothesis, no market sizing asserted)

Open core: the spec, engine, adapters and evidence tools open; paid managed advisor, rule-pack subscriptions, audit and validation services. The first wedge is the shadow audit. Market-size figures must be sourced (for example from the International Federation of Robotics) before any pitch.

## Risks we are tracking

Standalone robot-safety companies have found hardware-led safety hard to scale (a well-known perception-safety startup was sold for $8.7 million in 2024), so Nia is software-only and partner-led. A learned policy under a supervisory layer can still fail in ways rules do not describe; we publish where it does not help.
