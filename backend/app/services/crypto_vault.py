from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import os
from typing import Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AES_256_KEY_BYTES = 32
GCM_NONCE_BYTES = 12
GCM_TAG_BYTES = 16
CRYPTO_ALGORITHM = "AES-256-GCM"


class CryptoVerificationError(Exception):
    """Raised when AES-GCM authentication tag or structural validation fails."""


@dataclass(frozen=True)
class EncryptedPayload:
    nonce: bytes
    ciphertext: bytes
    tag: bytes

    @property
    def nonce_b64(self) -> str:
        return base64.b64encode(self.nonce).decode("ascii")

    @property
    def ciphertext_b64(self) -> str:
        return base64.b64encode(self.ciphertext).decode("ascii")

    @property
    def tag_b64(self) -> str:
        return base64.b64encode(self.tag).decode("ascii")

    def to_wire_dict(self) -> dict[str, str]:
        return {
            "algorithm": CRYPTO_ALGORITHM,
            "nonce_b64": self.nonce_b64,
            "ciphertext_b64": self.ciphertext_b64,
            "tag_b64": self.tag_b64,
        }

    @classmethod
    def from_wire_dict(cls, data: dict[str, str]) -> "EncryptedPayload":
        try:
            nonce = base64.b64decode(data["nonce_b64"], validate=True)
            ciphertext = base64.b64decode(data["ciphertext_b64"], validate=True)
            tag = base64.b64decode(data["tag_b64"], validate=True)
        except Exception as exc:
            raise CryptoVerificationError(f"Malformed encrypted payload encoding: {exc}") from exc
        return cls(nonce=nonce, ciphertext=ciphertext, tag=tag)


def generate_nonce_96bit() -> bytes:
    """Generate a fresh 96-bit cryptographically secure random nonce."""
    return os.urandom(GCM_NONCE_BYTES)


def build_aad(
    exam_id: int,
    centre_id: int,
    paper_id: int,
    manifest_version: str,
    payload_type: Literal["questions", "answer_key"],
) -> bytes:
    """
    Build deterministic Additional Authenticated Data (AAD) binding an encrypted
    payload to its exact exam, centre, paper, manifest version, and payload type.
    """
    if payload_type not in ("questions", "answer_key"):
        raise ValueError(f"Unsupported payload_type: {payload_type}")
    ctx = {
        "exam_id": exam_id,
        "centre_id": centre_id,
        "paper_id": paper_id,
        "manifest_version": manifest_version,
        "payload_type": payload_type,
    }
    return json.dumps(ctx, sort_keys=True, separators=(",", ":")).encode("utf-8")


def encrypt_aes_gcm(
    key: bytes,
    plaintext: bytes,
    aad: bytes,
    nonce: bytes | None = None,
) -> EncryptedPayload:
    """Encrypt plaintext with AES-256-GCM using a 256-bit key and 96-bit random nonce."""
    if len(key) != AES_256_KEY_BYTES:
        raise ValueError(f"AES-256-GCM requires a 32-byte key, got {len(key)} bytes.")

    actual_nonce = nonce if nonce is not None else generate_nonce_96bit()
    if len(actual_nonce) != GCM_NONCE_BYTES:
        raise ValueError(f"AES-GCM requires a 12-byte (96-bit) nonce, got {len(actual_nonce)} bytes.")

    aesgcm = AESGCM(key)
    combined = aesgcm.encrypt(actual_nonce, plaintext, aad)
    ciphertext = combined[:-GCM_TAG_BYTES]
    tag = combined[-GCM_TAG_BYTES:]
    return EncryptedPayload(nonce=actual_nonce, ciphertext=ciphertext, tag=tag)


def decrypt_aes_gcm(
    key: bytes,
    nonce: bytes,
    ciphertext: bytes,
    tag: bytes,
    aad: bytes,
) -> bytes:
    """
    Decrypt AES-256-GCM payload and strictly verify the 128-bit authentication tag.
    Fails securely without returning partial plaintext if verification fails.
    """
    if len(key) != AES_256_KEY_BYTES:
        raise CryptoVerificationError("Invalid AES-256-GCM key length.")
    if len(nonce) != GCM_NONCE_BYTES:
        raise CryptoVerificationError("Invalid AES-GCM nonce length.")
    if len(tag) != GCM_TAG_BYTES:
        raise CryptoVerificationError("Invalid AES-GCM authentication tag length.")

    aesgcm = AESGCM(key)
    try:
        return aesgcm.decrypt(nonce, ciphertext + tag, aad)
    except InvalidTag as exc:
        raise CryptoVerificationError(
            "AES-256-GCM authentication tag or AAD verification failed."
        ) from exc
