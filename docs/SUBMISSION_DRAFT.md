# Submission form: draft answers (edit with real results before submitting)

Rules: say only what is built and measured. Replace every [bracket] after the Motivo runs. Do not claim certification, compliance or Meta endorsement.

## Project description

Nia is a supervisory safety layer for machines that decide for themselves. It sits between a learned robot policy and the robot, checks what the machine is about to do (and what state it is really in) against explicit rules, and can only tighten: pass the action, substitute a safe fallback, or hand over to a human. It catches failures that proximity sensors do not: a declared mode that does not match behaviour, untrusted or excessive commands, stale sensor data and policy faults. Every decision is written to a tamper-evident, signed evidence log, and a Muse advisor turns that log into incident reports whose every sentence is checked against the evidence, and drafts rule proposals that are regression-tested and need human approval. We demonstrate it on [a pretrained Meta Motivo humanoid in simulation], measured against a policy alone and against a simple reactive stop over [N] held-out seeds, and we report where it does not help. Nia is simulation-only, not a certified safety function, and open about its limits.

## Describe your use of Meta products

- **Meta Motivo and HumEnv (FAIR)**: the test subject; Nia supervises a pretrained humanoid controller in simulation. [Describe what was run and measured.] Used under CC BY-NC 4.0 as a test subject only; not part of Nia.
- **Muse Spark Open (via Baseten, open weights)**: the advisor model for cited incident reports and rule proposals, called through an OpenAI-compatible endpoint. [Describe what was run: how many reports, checker pass rate.] Flagged for the open-weights prize.
- **Muse Spark (Meta Model API)**: [only if actually used: for what].
- **Muse Code**: used to build parts of the codebase test-first. [Say honestly which parts; the repository history shows it.]

## Why are Meta's models important to your solution?

Humanoid and whole-body control foundation models are becoming platforms that others build products on; a safety layer is only credible if it works with those open models directly. Motivo gives a real pretrained humanoid to supervise, and open-weight Muse models let the advisor run where an integrator controls the data and the cost. Muse models provide the advisory layer (explaining incidents with citations, drafting rule proposals) while the real-time decision path stays deterministic and model-free.

## Feedback on Meta products / partner technology

Keep a running list in `docs/FEEDBACK.md` during the build (latency, reasoning-output handling, tool-calling, Muse Code on Windows sandbox failures, Baseten reasoning effort behaviour).

## Checklist before submitting

- [ ] Public GitHub repo opens logged-out; README renders; no keys or `.venv` committed.
- [ ] Every number in the README exists in `results/`.
- [ ] 3-minute video shows only what was built during the event, labels Motivo as third-party, and states results are simulation.
- [ ] Team members entered on the form; track = Startups; theme chosen.
