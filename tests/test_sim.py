"""Smoke test: nia.sim package imports."""

from __future__ import annotations

import importlib


def test_sim_imports() -> None:
    pkg = importlib.import_module("nia.sim")
    assert pkg.__name__ == "nia.sim"
