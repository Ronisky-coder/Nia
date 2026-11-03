"""Smoke test: nia.core package imports."""

from __future__ import annotations

import importlib


def test_core_imports() -> None:
    pkg = importlib.import_module("nia.core")
    assert pkg.__name__ == "nia.core"
