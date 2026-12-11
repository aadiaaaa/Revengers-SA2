"""Shared hash-chain helpers for offline centre exam records (node and central server)."""
from __future__ import annotations

import hashlib
import json
from typing import Any

GENESIS_HASH = "0" * 64
RECORD_FIELDS = ("seq", "uid", "type", "assignment_id", "payload", "created_at")


def canonical(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def record_hash(prev_hash: str, record: dict[str, Any]) -> str:
    body = {k: record[k] for k in RECORD_FIELDS}
    return hashlib.sha256(prev_hash.encode("ascii") + canonical(body)).hexdigest()
