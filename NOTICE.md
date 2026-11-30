# Nia

Copyright 2026 Openwist Limited. Licensed under the Apache-2.0 licence (see LICENSE).
The names Nia and Openwist are not licensed for use as product or company names.

# NOTICE

## Provenance

All code in `src/nia/` was written during the Meta Global AI Developer Hackathon window (26 October to 4 November 2026). The Openwist Constitution for Vehicles and Robots and the Openwist website predate it and are referenced only as inputs.

## Third-party software and models (not distributed with Nia)

| Component | Role | Licence (verify at source) |
|---|---|---|
| Meta Motivo (FAIR) | Test subject in `examples/motivo` only | CC BY-NC 4.0 (non-commercial) |
| HumEnv (FAIR) | Simulation environment for the example | CC BY-NC 4.0 (non-commercial) |
| MuJoCo, PyTorch, Gymnasium | Used by the Motivo example in its own environment | See each project |
| Muse Spark / Muse Spark Open (Meta) | Models used by the advisor through the Meta Model API or Baseten | Per Meta's terms |
| PyYAML, cryptography, Pydantic, Typer, Pillow | Runtime and optional dependencies | See each project |

Nia is not affiliated with or endorsed by Meta. No third-party code has been copied into `src/nia`. Anything adapted later must be listed here with its source and licence.

## Interoperability (no code included)

`nia profile from-spec` reads the documented JSON shape of RobotForge robot specs (RobotForge is Apache-2.0, by its own authors). No RobotForge code or data is copied into Nia. Nia is not affiliated with or endorsed by RobotForge or its authors.
