"""Smoke test: nia.spec package imports."""

from __future__ import annotations

import importlib


def test_spec_imports() -> None:
    pkg = importlib.import_module("nia.spec")
    assert pkg.__name__ == "nia.spec"
