"""Smoke test: nia.lifecycle package imports."""

from __future__ import annotations

import importlib


def test_lifecycle_imports() -> None:
    pkg = importlib.import_module("nia.lifecycle")
    assert pkg.__name__ == "nia.lifecycle"
