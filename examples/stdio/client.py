"""Minimal Python client for `nia serve --stdio` (protocol nia-stdio/0).

    python examples/stdio/client.py [pack-folder]

Any language can do the same: start the process, write one JSON object per line, read one JSON object per line.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


class NiaError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


class NiaClient:
    def __init__(self, command: list[str] | None = None, cwd: str | None = None) -> None:
        cmd = command or [sys.executable, "-m", "nia.runtime.cli", "serve", "--stdio"]
        self._proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      text=True, encoding="utf-8", bufsize=1)
        self._next = 1

    def request(self, method: str, **params: Any) -> dict[str, Any]:
        assert self._proc.stdin is not None and self._proc.stdout is not None
        rid, self._next = self._next, self._next + 1
        self._proc.stdin.write(json.dumps({"id": rid, "method": method, "params": params}) + "\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise NiaError("closed", "the server closed the connection")
        reply = json.loads(line)
        if "error" in reply:
            raise NiaError(reply["error"]["code"], reply["error"]["message"])
        result: dict[str, Any] = reply["result"]
        return result

    def close(self) -> int:
        try:
            self.request("shutdown")
        except NiaError:
            pass
        assert self._proc.stdin is not None
        self._proc.stdin.close()
        return self._proc.wait(timeout=10)


def main() -> None:
    pack = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "demo_pack")
    client = NiaClient()
    print("hello:", client.request("hello")["protocol"])
    loaded = client.request("load", pack=pack)
    print(f"loaded {loaded['profile']}: {len(loaded['rules'])} rules")
    base = {"mode": "active", "com_speed_mps": 0.5, "cmd_speed_mps": 0.5, "person_zone_active": False,
            "stop_margin_m": 3.0, "obs_age_ms": 0, "fallen": False}
    nominal = client.request("decide", now_ms=1000, signals=base)
    print("nominal ->", nominal["outcome"], nominal["unknown_signals"] or "")
    result = client.request("decide", now_ms=1050, signals={"mode": "standby"})
    print("standby while moving ->", result["outcome"], result["violated_rules"])
    client.close()


if __name__ == "__main__":
    main()
