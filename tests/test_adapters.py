"""Smoke test: nia.adapters package imports."""

from __future__ import annotations

import importlib


def test_adapters_imports() -> None:
    pkg = importlib.import_module("nia.adapters")
    assert pkg.__name__ == "nia.adapters"
