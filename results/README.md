# Results

Everything here was produced by the code in this repository (`nia eval`, `nia report`, `nia compose`, `video/make_demo_video.py`). Nothing is hand-edited.

| Folder | What it is |
|---|---|
| `tuning/` | Seeds 0 to 19, used to look at behaviour and fix thresholds |
| `evaluation/` | Held-out seeds 100 to 199, run once after thresholds were committed. `SUMMARY.md` lists every metric with intervals and the pre-registered pass or fail verdicts |
| `*/traces/` | Per-step traces for a few seeds (what the videos are built from) |
| `evaluation/videos/` | Side-by-side evidence clips: left = policy plus reactive stop, right = plus Nia |

**These are results on a toy environment, not on Meta Motivo.** The toy environment validates the machinery (rules, wrapper, evidence, statistics, videos). Motivo results go in `results/motivo/` after the procedure in `docs/EXPERIMENT_PROTOCOL.md`; until that folder exists, no Motivo claim should be made anywhere.

Reproduce: `nia eval scenarios/toy --seeds 100-199 --out results/evaluation --split evaluation --trace-seeds 100,101` then `nia report results/evaluation`.
