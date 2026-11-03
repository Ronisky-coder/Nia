"""Feasibility smoke test: can this machine run Meta Motivo in HumEnv on CPU?

Run it in a SEPARATE virtual environment (do not install into the nia venv):

    python -m venv .venv-motivo
    .\\.venv-motivo\\Scripts\\Activate.ps1
    pip install "metamotivo[huggingface,humenv] @ git+https://github.com/facebookresearch/metamotivo.git"
    python motivo_smoke.py

Written from the public README (untested by the author). If a function name differs,
the script prints what is available; paste the full output back so the adapter can be
designed from facts, not guesses.

Licence note: Meta Motivo and HumEnv are CC BY-NC 4.0 (non-commercial). Treat them as a
test subject for Nia, never as a dependency of the Nia package.
"""
from __future__ import annotations

import inspect
import sys
import time
import traceback

import numpy as np


def step(msg: str) -> None:
    print(f"\n== {msg}", flush=True)


step("imports")
try:
    import gymnasium
    import torch
    from humenv import make_humenv
    from metamotivo.fb_cpr.huggingface import FBcprModel
except Exception:  # noqa: BLE001
    traceback.print_exc()
    sys.exit("IMPORT FAILED: copy everything above and send it back.")
print("torch", torch.__version__, "| gymnasium", gymnasium.__version__)

step("make_humenv signature")
print(inspect.signature(make_humenv))

step("create environment")
try:
    made = make_humenv(num_envs=1, wrappers=[gymnasium.wrappers.FlattenObservation],
                       state_init="Default")
except TypeError:
    print("keyword arguments not accepted; trying defaults")
    made = make_humenv()
env = made[0] if isinstance(made, tuple) else made
print("env type:", type(env))
print("action space:", getattr(env, "action_space", None))
print("observation space:", getattr(env, "observation_space", None))

step("reset")
reset_out = env.reset()
obs = reset_out[0] if isinstance(reset_out, tuple) else reset_out
obs_arr = np.asarray(obs, dtype=np.float32)
print("observation shape:", obs_arr.shape)
is_info_tuple = isinstance(reset_out, tuple) and isinstance(reset_out[1], dict)
print("reset info keys:", list(reset_out[1].keys()) if is_info_tuple else None)
base = getattr(env, "unwrapped", env)
print("unwrapped type:", type(base))
print("attributes mentioning data/model/mj/qpos:",
      [a for a in dir(base) if any(k in a.lower() for k in ("data", "model", "mj", "qpos", "qvel", "physics"))][:30])

step("load model (downloads weights from Hugging Face on first run)")
model = FBcprModel.from_pretrained("facebook/metamotivo-S-1", device="cpu")
print("public methods:", [m for m in dir(model) if not m.startswith("_")][:40])
z = model.sample_z(1)
print("z shape:", tuple(z.shape))

step("run 200 steps")
latencies: list[float] = []
rewards: list[float] = []
ended_at = None
for i in range(200):
    o = torch.as_tensor(np.asarray(obs, dtype=np.float32)).reshape(1, -1)
    t0 = time.perf_counter()
    with torch.no_grad():
        action = model.act(o, z, mean=True)
    latencies.append((time.perf_counter() - t0) * 1000)
    a = action.detach().cpu().numpy() if hasattr(action, "detach") else np.asarray(action)
    try:
        out = env.step(a.reshape(a.shape[-1]))
    except Exception:  # noqa: BLE001 - some builds expect a batch dimension
        out = env.step(a.reshape(1, -1))
    obs, reward, terminated, truncated = out[0], out[1], out[2], out[3]
    rewards.append(float(np.mean(reward)))
    if bool(np.any(terminated)) or bool(np.any(truncated)):
        ended_at = i
        break

print(f"action shape: {a.shape}")
print("last step info keys:", list(out[4].keys()) if len(out) > 4 and isinstance(out[4], dict) else None)
print(f"model.act latency: mean {np.mean(latencies):.2f} ms, p95 {np.percentile(latencies, 95):.2f} ms")
print(f"mean reward {np.mean(rewards):.3f}; episode ended at step: {ended_at}")

step("optional: render one frame")
try:
    frame = env.render()
    if frame is not None:
        import imageio.v2 as imageio

        imageio.imwrite("motivo_frame.png", np.asarray(frame))
        print("saved motivo_frame.png", np.asarray(frame).shape)
    else:
        print("render() returned None")
except Exception as exc:  # noqa: BLE001
    print("render failed (not fatal):", repr(exc))

print("\nSMOKE TEST PASSED: copy the full output back.")
