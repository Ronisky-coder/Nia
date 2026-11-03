"""Smoke test: nia.runtime package imports."""

from __future__ import annotations

import importlib


def test_runtime_imports() -> None:
    pkg = importlib.import_module("nia.runtime")
    assert pkg.__name__ == "nia.runtime"
