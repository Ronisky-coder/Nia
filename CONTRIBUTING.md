# Contributing to Nia

Thank you for helping. Nia is a safety layer, so we value careful, tested changes over fast ones.

## Set up

```
python -m venv .venv
.venv/Scripts/Activate.ps1        # Windows PowerShell; on macOS and Linux: source .venv/bin/activate
pip install -e ".[dev]"
python scripts/dev.py check       # lint, types and tests must pass
python scripts/try_it.py          # end-to-end demo
```

## Rules

1. **Tests first.** New behaviour needs a failing test before the code.
2. **Tighten-only.** Nothing may let Nia loosen a limit, create new motion, or treat missing data as safe.
3. **No model or network in the real-time path.** Models live in `nia.advisor` only.
4. **No Motivo-stack imports under `src/nia`** (metamotivo, humenv, torch, mujoco, gymnasium).
5. **Never relax a rule, threshold or test to make something pass.** Report the failure.
6. **Honest claims.** No certification, compliance or endorsement claims in code, docs or results.

## Licence and sign-off

By contributing you agree your work is licensed under Apache-2.0 (the project licence) and you certify the Developer
Certificate of Origin (https://developercertificate.org/). Sign each commit with `git commit -s`.

## Adding things

See the recipes in `MUSE_PROMPT.md` ("How to extend Nia") for a new profile, environment, scenario or metric.
