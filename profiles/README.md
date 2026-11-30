# profiles/

Machine Profiles and rule packs live here (one folder per machine type, e.g.
`robot_cell/`, `amr/`, `ev_road/`, `humanoid_stub/`). Each holds a `profile.yaml`
with signals, limits and actions, plus a signed `rules.yaml`.

Populated from M1 onward. All numeric thresholds are placeholders to be
calibrated per machine and validated by a safety engineer.
