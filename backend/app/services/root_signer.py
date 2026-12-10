from __future__ import annotations

from abc import ABC, abstractmethod
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from app.config import settings

COMMITMENT_VERSION = "1.0"
COMMITMENT_DOMAIN_TAG = b"GHOST-PAPER-2.0-MERKLE-ROOT-COMMITMENT-V1\n"


def canonicalize_root_commitment(commitment: dict[str, Any]) -> bytes:
    """Domain-separated canonical serialization for Ed25519 root commitment signing."""
    payload = json.dumps(commitment, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return COMMITMENT_DOMAIN_TAG + payload


def compute_commitment_hash(commitment: dict[str, Any]) -> str:
    return hashlib.sha256(canonicalize_root_commitment(commitment)).hexdigest()


def build_root_commitment(
    *,
    exam_id: int,
    registry_id: int,
    registry_version: int,
    merkle_root: str,
    leaf_count: int,
    signing_key_id: str,
    created_at: datetime | None = None,
) -> dict[str, Any]:
    ts = (created_at or datetime.now(timezone.utc)).isoformat()
    return {
        "commitment_version": COMMITMENT_VERSION,
        "exam_id": int(exam_id),
        "registry_id": int(registry_id),
        "registry_version": int(registry_version),
        "merkle_root": str(merkle_root).lower(),
        "leaf_count": int(leaf_count),
        "created_at": ts,
        "signing_key_id": signing_key_id,
        "signature_algorithm": "Ed25519",
    }


def sign_root_commitment(commitment: dict[str, Any], private_key: Ed25519PrivateKey) -> str:
    canonical = canonicalize_root_commitment(commitment)
    sig = private_key.sign(canonical)
    return base64.b64encode(sig).decode("ascii")


def verify_root_commitment_signature(
    commitment: dict[str, Any],
    signature_b64: str,
    public_key: Ed25519PublicKey,
) -> bool:
    try:
        sig = base64.b64decode(signature_b64, validate=True)
        canonical = canonicalize_root_commitment(commitment)
        public_key.verify(sig, canonical)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


class CommitmentArchiveError(Exception):
    """Raised when archived root commitment storage or retrieval fails."""


class CommitmentArchive(ABC):
    """
    Abstraction for independent root commitment archival outside the primary mutable
    assignment database (can be swapped for WORM S3 Object Lock, transparency log, etc.).
    """

    @abstractmethod
    def archive_commitment(self, archive_ref: str, bundle: dict[str, Any]) -> None:
        """Persist signed root commitment bundle under an opaque archive_ref."""

    @abstractmethod
    def load_commitment(self, archive_ref: str) -> dict[str, Any]:
        """Retrieve signed root commitment bundle by archive_ref."""


class LocalCommitmentArchive(CommitmentArchive):
    """
    Development filesystem archive storing signed root commitment JSON files outside
    PostgreSQL under `backend/.commitments/` with strict path-traversal confinement.
    """

    def __init__(self, root_dir: str | Path | None = None) -> None:
        self._root = Path(root_dir or settings.commitment_archive_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, archive_ref: str) -> Path:
        candidate = (self._root / archive_ref).resolve()
        if self._root not in candidate.parents and candidate != self._root:
            raise CommitmentArchiveError("Invalid archive reference path traversal attempt.")
        return candidate

    def archive_commitment(self, archive_ref: str, bundle: dict[str, Any]) -> None:
        target = self._resolve_safe_path(archive_ref)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise CommitmentArchiveError(
                f"Commitment archive '{archive_ref}' already exists and is immutable."
            )
        raw = json.dumps(bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        target.write_bytes(raw)

    def load_commitment(self, archive_ref: str) -> dict[str, Any]:
        target = self._resolve_safe_path(archive_ref)
        if not target.exists():
            raise CommitmentArchiveError(f"Archived commitment '{archive_ref}' not found.")
        return json.loads(target.read_bytes().decode("utf-8"))


_default_archive: CommitmentArchive | None = None


def get_commitment_archive() -> CommitmentArchive:
    global _default_archive
    if _default_archive is None:
        _default_archive = LocalCommitmentArchive()
    return _default_archive
