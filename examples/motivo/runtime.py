"""Real Motivo plumbing (needs torch, humenv and metamotivo installed in your own venv).

Follows the public Motivo README. Details not confirmed on your machine are FACT NEEDED in
docs/MOTIVO_FACTS.md: paste the smoke-test output there and adjust here if a name differs.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from backend import MotivoBackend, load_calibration


class FBcprAdapter:
    """Thin wrapper over the pretrained model: sample prompts and compute actions on CPU."""

    def __init__(self, model_name: str = "facebook/metamotivo-S-1", device: str = "cpu") -> None:
        import torch
        from metamotivo.fb_cpr.huggingface import FBcprModel

        self._torch, self._device = torch, device
        try:
            self.model = FBcprModel.from_pretrained(model_name, device=device)
        except TypeError:
            self.model = FBcprModel.from_pretrained(model_name)
            self.model.to(device)

    def sample_z(self, seed: int) -> Any:
        self._torch.manual_seed(seed)
        return self.model.sample_z(1)

    def act(self, obs: Any, z: Any) -> Any:
        t = self._torch.as_tensor(obs, dtype=self._torch.float32, device=self._device).reshape(1, -1)
        with self._torch.no_grad():
            a = self.model.act(t, z, mean=True)
        return a.detach().cpu().numpy().reshape(-1)

    def z_to_list(self, z: Any) -> list[float]:
        return z.detach().cpu().numpy().reshape(-1).tolist()

    def z_from_list(self, values: list[float]) -> Any:
        return self._torch.as_tensor(values, dtype=self._torch.float32, device=self._device).reshape(1, -1)


_ENV: Any = None


def env_factory(seed: int) -> Any:
    """One shared HumEnv instance (reset(seed=...) re-seeds it per episode)."""
    global _ENV
    if _ENV is None:
        import gymnasium
        from humenv import make_humenv

        made = make_humenv(num_envs=1, wrappers=[gymnasium.wrappers.FlattenObservation],
                           state_init="Default")
        _ENV = made[0] if isinstance(made, tuple) else made
    return _ENV


def make_backend(pack: Path, calibration_dir: Path, model_name: str = "facebook/metamotivo-S-1",
                 device: str = "cpu") -> MotivoBackend:
    adapter = FBcprAdapter(model_name, device)
    return MotivoBackend(pack, adapter, env_factory, load_calibration(calibration_dir, adapter))


Factory = Callable[[int], Any]
