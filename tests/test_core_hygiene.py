"""The edge core must never import model clients or network libraries."""

from __future__ import annotations

import ast
from pathlib import Path

_NETWORK_ROOTS = frozenset(
    {
        "openai",
        "anthropic",
        "httpx",
        "requests",
        "urllib3",
        "aiohttp",
        "socket",
        "ssl",
        "http",
        "urllib",
        "ftplib",
        "smtplib",
        "poplib",
        "imaplib",
        "telnetlib",
        "xmlrpc",
        "paho",
        "mqtt",
        "websockets",
        "websocket",
        "grpc",
        "zmq",
        "pyzmq",
        "mistralai",
        "cohere",
        "boto3",
        "botocore",
        "fastapi",
        "uvicorn",
        "starlette",
    }
)

_BANNED_CALLS = frozenset({"eval", "exec", "__import__"})


def _core_files() -> list[Path]:
    root = Path(__file__).resolve().parent.parent / "src" / "nia" / "core"
    return sorted(root.glob("*.py"))


def test_core_imports_are_offline() -> None:
    files = _core_files()
    assert files, "expected core sources"
    offenders: list[str] = []
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in _NETWORK_ROOTS:
                        offenders.append(f"{path.name}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                module = (node.module or "").split(".")[0]
                if module in _NETWORK_ROOTS:
                    offenders.append(f"{path.name}: from {node.module} import ...")
    assert offenders == []


def test_core_has_no_eval_or_exec() -> None:
    files = _core_files()
    assert files, "expected core sources"
    offenders: list[str] = []
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in _BANNED_CALLS
            ):
                offenders.append(f"{path.name}:{node.lineno}: {node.func.id}()")
    assert offenders == []


# ---- package-wide rules added with the Motivo plan ---------------------------------------

_MOTIVO_STACK = frozenset({"metamotivo", "humenv", "torch", "mujoco", "gymnasium"})
_CLOCK_CALLS = {("time", "time"), ("time", "monotonic"), ("time", "perf_counter"),
                ("datetime", "now"), ("datetime", "utcnow")}


def _imports(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            roots.add((node.module or "").split(".")[0])
    return roots


def _package_files(*, skip: tuple[str, ...] = ()) -> list[Path]:
    root = Path(__file__).resolve().parent.parent / "src" / "nia"
    return [p for p in sorted(root.rglob("*.py")) if not any(part in skip for part in p.parts)]


def test_nothing_in_the_package_imports_the_motivo_stack() -> None:
    offenders = [f"{p.name}: {sorted(_imports(p) & _MOTIVO_STACK)}"
                 for p in _package_files() if _imports(p) & _MOTIVO_STACK]
    assert offenders == []


def test_only_the_advisor_may_import_model_or_network_libraries() -> None:
    banned = _NETWORK_ROOTS | {"openai"}
    offenders = [f"{p.relative_to(p.parents[2])}: {sorted(_imports(p) & banned)}"
                 for p in _package_files(skip=("advisor",)) if _imports(p) & banned]
    assert offenders == []


def test_core_and_adapters_never_read_a_clock() -> None:
    offenders: list[str] = []
    for p in _package_files(skip=("advisor", "evaluation", "runtime", "sim", "spec", "lifecycle")):
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and (node.func.value.id, node.func.attr) in _CLOCK_CALLS):
                offenders.append(f"{p.name}:{node.lineno}")
    assert offenders == []
