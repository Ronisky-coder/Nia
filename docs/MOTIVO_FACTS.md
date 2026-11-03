# Motivo facts (fill in after running motivo_smoke.py)

Paste the full smoke-test output below, then answer. Anything unknown stays "unknown"; do not guess.

```
<paste output here>
```

| # | Question | Answer |
|---|---|---|
| 1 | Observation size and action size | |
| 2 | Control step (seconds) and how it was measured | |
| 3 | Does `env.reset()` return `(obs, info)`? Is the env single or batched? | |
| 4 | Attribute path to the MuJoCo data handle (qpos, qvel, time) | |
| 5 | Is the root a free joint (qpos[0:7] = position + quaternion wxyz; qvel[0:6])? | |
| 6 | Time per `model.act` and per `env.step` on CPU | |
| 7 | Does `env.render()` return RGB frames offscreen on this machine? | |
| 8 | Is the default initial state standing or a T-pose? | |
| 9 | How are prompts (z) produced without extra downloads? Is a replay buffer needed for reward prompts? | |
| 10 | Can external forces be applied to the torso (push scenario)? | |
| 11 | Is the episode terminated on a fall, and how? | |
| 12 | Exact licence text for Motivo weights, Motivo code and HumEnv | |

If #4 or #5 differ from the assumptions in `examples/motivo/backend.py` (`MujocoStateReader`), fix the reader first; every signal depends on it.
