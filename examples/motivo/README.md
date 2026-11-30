# Meta Motivo example (optional, separate environment)

**Meta Motivo and HumEnv are by Meta (FAIR) and licensed CC BY-NC 4.0 (non-commercial).** They are the test subject, are not part of Nia, and are never imported by anything in `src/nia`. You install them yourself.

## Setup (separate virtual environment)

```powershell
cd <repo root>
python -m venv .venv-motivo
.\.venv-motivo\Scripts\Activate.ps1
pip install "metamotivo[huggingface,humenv] @ git+https://github.com/facebookresearch/metamotivo.git"
pip install -e ".[viz]"        # Nia itself, editable, plus Pillow
python motivo_smoke.py         # run the smoke test first; paste the output into docs/MOTIVO_FACTS.md
```

Run the example scripts from `examples/motivo` (they import `backend` and `runtime` from this folder):

```powershell
cd examples\motivo
python calibrate.py --out ..\..\profiles\humanoid_motivo\calibration
python run_episode.py --scenario ..\..\scenarios\humanoid\h01_standby.yaml --seed 100 --config C --trace ..\..\results\motivo\h01_100_C.jsonl --record-frames ..\..\results\motivo\frames_C
```

Follow `docs/EXPERIMENT_PROTOCOL.md` for the tuning and held-out evaluation procedure.

## What is tested and what is not

`tests/test_motivo_glue.py` exercises the glue (state reader, sensor freeze, baseline stop, policy prompts, extractor, backend wiring) against a **fake** humanoid. It does not test Motivo. How the real pretrained model behaves is what calibration and evaluation measure.

## Third-party notice

Meta Motivo and HumEnv by Meta (FAIR), CC BY-NC 4.0. Nia is not affiliated with or endorsed by Meta.
