"""Tamper-evident evidence log: an append-only JSON Lines hash chain with signed checkpoints.

Each record carries ``seq``, ``prev`` (hash of the previous record) and ``hash`` (SHA-256 over
``prev`` plus the canonical JSON of the record body). Editing, deleting, reordering or
duplicating a record breaks the chain at a known sequence number. Checkpoints sign the chain
head with Ed25519 so truncating the tail or re-writing the whole file with a new chain is also
detected. The core stays offline and deterministic: ``t_ms`` is supplied by the caller.

Keys are files supplied by the caller; this module never writes a private key anywhere unless
asked to by ``generate_keypair`` (tests and the ``nia keygen`` command).
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


def canonical(body: Any) -> str:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _hash(prev: str, record: dict[str, Any]) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256((prev + canonical(body)).encode("utf-8")).hexdigest()


# ---- keys -------------------------------------------------------------------------------


def generate_keypair(private_path: Path, public_path: Path) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.generate()
    raw_priv = key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
    )
    raw_pub = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    private_path.write_text(raw_priv.hex(), encoding="ascii")
    public_path.write_text(raw_pub.hex(), encoding="ascii")


def _load_private(path: Path) -> Any:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(path.read_text("ascii").strip()))


def _load_public(path: Path) -> Any:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    return Ed25519PublicKey.from_public_bytes(bytes.fromhex(path.read_text("ascii").strip()))


# ---- writer -----------------------------------------------------------------------------


class EvidenceWriter:
    """Append records. Call ``close()`` to write the final signed checkpoint."""

    def __init__(
        self, path: Path, *, signing_key: Path | None = None, checkpoint_every: int = 200
    ) -> None:
        self._path = path
        self._key = _load_private(signing_key) if signing_key is not None else None
        self._every = checkpoint_every
        self._seq = 0
        self._prev = GENESIS
        self._file = path.open("w", encoding="utf-8", newline="\n")
        self.record(0, "genesis", {"format": 1})

    def record(self, t_ms: int, kind: str, body: dict[str, Any]) -> None:
        rec: dict[str, Any] = {
            "seq": self._seq, "prev": self._prev, "t_ms": t_ms, "type": kind, "body": body,
        }
        rec["hash"] = _hash(self._prev, rec)
        self._file.write(canonical(rec) + "\n")
        self._prev = rec["hash"]
        self._seq += 1
        if self._every and kind != "checkpoint" and self._seq % self._every == 0:
            self._checkpoint(t_ms)

    def _checkpoint(self, t_ms: int) -> None:
        body: dict[str, Any] = {"count": self._seq, "head": self._prev}
        if self._key is not None:
            body["sig"] = base64.b64encode(self._key.sign(self._prev.encode("ascii"))).decode()
        self.record(t_ms, "checkpoint", body)

    def close(self, t_ms: int = 0) -> None:
        if not self._file.closed:
            self._checkpoint(t_ms)
            self._file.flush()
            self._file.close()

    def __enter__(self) -> EvidenceWriter:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


# ---- sampling policy for the wrapper ----------------------------------------------------


def make_sink(writer: EvidenceWriter, *, snapshot_every: int = 20) -> Callable[[dict[str, Any]], None]:
    """Wrapper sink that keeps every non-ALLOW decision, every change of outcome, every command
    and release, plus a periodic snapshot. Quiet ALLOW steps are not stored."""
    last_outcome = {"value": "ALLOW"}

    def sink(event: dict[str, Any]) -> None:
        t_ms = int(event.get("t_ms", 0))
        if event["type"] != "step":
            writer.record(t_ms, event["type"], event)
            return
        outcome = str(event["outcome"])
        keep = (
            outcome != "ALLOW"
            or outcome != last_outcome["value"]
            or event["step"] % snapshot_every == 0
        )
        last_outcome["value"] = outcome
        if keep:
            writer.record(t_ms, "step", event)

    return sink


# ---- verification -----------------------------------------------------------------------


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    first_bad_seq: int | None
    reason: str
    records: int

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "first_bad_seq": self.first_bad_seq, "reason": self.reason,
                "records": self.records}


def read_records(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def verify_log(path: Path, public_key: Path | None = None) -> VerifyResult:
    try:
        records = read_records(path)
    except (OSError, ValueError) as exc:
        return VerifyResult(False, None, f"unreadable log: {exc}", 0)
    if not records:
        return VerifyResult(False, None, "empty log", 0)
    pub = _load_public(public_key) if public_key is not None else None
    prev = GENESIS
    for index, rec in enumerate(records):
        seq = rec.get("seq")
        if seq != index:
            return VerifyResult(False, index, f"sequence break: expected {index}, found {seq}",
                                len(records))
        if rec.get("prev") != prev:
            return VerifyResult(False, index, "chain break: previous hash does not match",
                                len(records))
        if _hash(prev, rec) != rec.get("hash"):
            return VerifyResult(False, index, "record hash mismatch (record was edited)",
                                len(records))
        if rec.get("type") == "checkpoint":
            body = rec.get("body", {})
            if body.get("head") != prev or body.get("count") != index:
                return VerifyResult(False, index, "checkpoint does not match the chain",
                                    len(records))
            if pub is not None:
                try:
                    pub.verify(base64.b64decode(body.get("sig", "")), prev.encode("ascii"))
                except Exception:  # noqa: BLE001 - any failure means the signature is bad
                    return VerifyResult(False, index, "bad checkpoint signature", len(records))
        prev = rec["hash"]
    if records[-1].get("type") != "checkpoint":
        return VerifyResult(False, len(records) - 1, "log is truncated or was not closed",
                            len(records))
    return VerifyResult(True, None, "ok", len(records))
