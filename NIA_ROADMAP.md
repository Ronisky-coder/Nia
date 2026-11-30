# Nia roadmap: a serious safety layer (supersedes `NIA_V0_2_SCOPE.md`)

**Decision:** Nia is Openwist's flagship product and gets the founder's main effort. "Strong" does not mean "more features." It means a safety layer people can trust because it is correct, verifiable, honestly documented, reviewed by others, and proven on real machines in stages. We do not claim certification; we build the evidence that earns trust.

Assumes roughly 15 to 20 hours a week. If it is less, stretch the weeks, never the gates.

## What "strong" means (the gates)

| Gate | Meaning | Evidence |
|---|---|---|
| G1 Correctness | The decision engine behaves as specified, including on inputs nobody thought of | Property tests on tighten-only authority and unknown-is-conservative; mutation testing of the rule engine and arbiter with a stated target and the survivors documented; fuzzing of the loader, the wire protocol and the evidence parser |
| G2 Independence | A second implementation agrees with the first | A compiled core (Rust) differential-tested against the Python reference on at least 100,000 random states with identical decisions; shared conformance vectors |
| G3 Security | Nia itself is hard to attack or tamper with | Written threat model (what an attacker can do to rules, keys, logs, wire protocol); signed releases, SBOM, `pip-audit` clean, reproducible builds; key-management guide; `SECURITY.md` with a disclosure process |
| G4 Traceability | Every rule can be traced to a reason | Rule to Constitution article to test to scenario table, generated and checked in CI |
| G5 Real validation | Works on something that is not a toy | A real learned policy evaluated with held-out seeds, failures included; then a real robot or real logs in shadow mode |
| G6 External review | Someone independent has tried to break the argument | A safety case (claims, arguments, evidence, stated gaps) read by at least one independent safety or robotics engineer, feedback published |
| G7 Honest docs | Limits are as visible as strengths | `LIMITATIONS.md`, compatibility and deprecation policy, results with intervals and failures |

## Phases

### Phase 0: foundation (weeks 1 to 2)
- Run the first real `ruff` and `mypy` check and fix everything (Muse task T1).
- Choose the licence. Add `SECURITY.md`, a clean `CHANGELOG.md`, a public roadmap.
- CI on Windows, macOS and Linux, Python 3.11 to 3.13. Release `0.2.0-rc` to TestPyPI and verify clean installs on each system.
- Start the threat model (one page is enough to begin).
- **Gate:** CI green on three systems; clean install works everywhere.

### Phase 1: a pluggable core (weeks 3 to 8)
- `nia lint`: static checks for profiles and rule packs.
- `nia serve --stdio`: JSON-lines protocol on standard input and output, standard library only, so any language can use Nia (protocol document and tests, including malformed input).
- Spec v0.1: profile, rule and evidence formats written down, with conformance vectors exported from the Python reference.
- Property tests and fuzzing for G1; threat model and supply-chain basics for G3.
- Release `0.2.0`.
- **Gates:** G1 (first pass), G3 (first pass), a non-Python client works.

### Phase 2: real-world proof (weeks 9 to 14)
- Wrap a real learned policy through the Gymnasium wrapper (Project Cortex on Pendulum and CartPole, which you own, or a LeRobot simulated arm). Calibrate on tuning seeds, commit thresholds, run held-out seeds once, publish everything.
- Fix what the results expose (for example, the rate-of-change rule for the 4% residual falls).
- Shadow mode on real data: a small real robot, a university lab, or recorded logs from a partner. Replay and report what Nia would have flagged.
- First external reviewer reads the threat model and the safety-case outline.
- **Gates:** G5 (policy and shadow data), G6 (first review), G4 (traceability table in CI).

### Phase 3: hardening and adoption (weeks 15 to 24)
- Rust core with Python bindings, differential-tested against the reference (G2); static binaries per operating system.
- ROS 2 adapter (shadow mode first) and a read-only OPC UA adapter, each built when a real user needs it.
- Safety case v1; mapping of evidence to the record-keeping and change-control expectations of relevant standards and regulation (ISO 10218:2025 cybersecurity content, the EU Machinery Regulation), reviewed by someone qualified. No compliance claims.
- Two or three shadow audits with external sites; publish anonymised findings with permission.
- **Gates:** G2, G6 (safety case reviewed), G7.

### Phase 4: pilots and company decisions (month 7 onward)
- Pilot with an integrator or fleet operator, shadow then gated. Decide commercial shape from real demand (open core: engine and formats open; paid audits, rule-pack subscriptions, advisor, validation services).

## People, because one person cannot be the only reviewer

- A functional-safety or robotics-safety advisor, even a few hours a month (a university mechatronics or robotics lecturer is the realistic first ask).
- One systems engineer or Rust contributor for Phase 3.
- A real user at a real site for Phase 2.
- Where to look: your university's engineering faculty, Kenyan robotics and electric-mobility communities, ROS Discourse, the LeRobot community, and the people you met in the hackathon Discord.

## Non-goals (until the gates above are met)

Certification claims; a hosted service; many adapters nobody asked for; a flashy dashboard; more Openwist products competing for the same hours. Ideas go in `IDEAS.md` and enter the plan only at a phase boundary.

## How to work

- One task per session; tests first; you run `python scripts/dev.py check`; commit after every green block; end each week with a changelog line and one honest note on what is not done.
- Every public claim (site, README, PyPI page) matches what is built: simulation only until Phase 2 gates say otherwise; not certified; no Meta endorsement.
- Never relax a rule or threshold to make a test pass; report failures.

## The first two weeks, concretely

1. Run `ruff` and `mypy`, give Muse the findings (T1), get `check` green.
2. Licence decision; add `SECURITY.md`.
3. CI matrix; TestPyPI release; clean-install checks on each OS.
4. Write the one-page threat model.
5. Send three emails: a safety or robotics advisor, a lab that could host a shadow test, and a robotics community post asking for feedback.
