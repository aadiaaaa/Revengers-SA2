from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import os
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

TOKEN_MAGIC = b"GPR4"
TOKEN_VERSION = 1
MAX_TOKEN_BYTES = 200
TOKEN_SIGNING_DOMAIN = b"GHOST-PAPER-2.0-RELEASE-TOKEN-V1\x00"

# Fixed 178-byte binary layout:
# 4s  magic ("GPR4")
# B   token_version (1)
# B   release_scope_code (1..4)
# I   exam_id
# I   centre_id
# H   registry_version
# I   package_id
# H   package_version
# 16s package_hash_prefix (first 16 bytes of SHA-256 package_hash)
# 16s merkle_root_prefix (first 16 bytes of Merkle root)
# 16s cert_hash_prefix (first 16 bytes of ReleaseCertificate SHA-256)
# I   release_request_id
# Q   window_start_ts (uint64 UTC seconds)
# Q   expires_at_ts (uint64 UTC seconds)
# 16s token_nonce (128-bit CSPRNG nonce)
# 8s  key_id_digest (first 8 bytes of SHA-256(issuer_key_id))
# 64s ed25519_signature (over TOKEN_SIGNING_DOMAIN + first 114 bytes)
TOKEN_STRUCT_FMT = "!4sBBIIHIH16s16s16sIQQ16s8s64s"
TOKEN_PAYLOAD_FMT = "!4sBBIIHIH16s16s16sIQQ16s8s"
EXPECTED_PAYLOAD_BYTES = struct.calcsize(TOKEN_PAYLOAD_FMT)  # 114 bytes
EXPECTED_TOKEN_BYTES = struct.calcsize(TOKEN_STRUCT_FMT)     # 178 bytes

assert EXPECTED_PAYLOAD_BYTES == 114
assert EXPECTED_TOKEN_BYTES == 178
assert EXPECTED_TOKEN_BYTES <= MAX_TOKEN_BYTES

SCOPE_TO_CODE = {
    "all_centres": 1,
    "online_only": 2,
    "offline_only": 3,
    "single_centre": 4,
}
CODE_TO_SCOPE = {v: k for k, v in SCOPE_TO_CODE.items()}


class ReleaseTokenError(Exception):
    """Raised when a compact binary release token is malformed or fails verification."""


@dataclass(frozen=True)
class ParsedReleaseToken:
    token_version: int
    release_scope: str
    exam_id: int
    centre_id: int
    registry_version: int
    package_id: int
    package_version: int
    package_hash_prefix: bytes
    merkle_root_prefix: bytes
    cert_hash_prefix: bytes
    release_request_id: int
    window_start_ts: int
    expires_at_ts: int
    token_nonce: bytes
    key_id_digest: bytes
    signature: bytes
    raw_bytes: bytes

    @property
    def token_nonce_hex(self) -> str:
        return self.token_nonce.hex()


def compute_key_id_digest(key_id: str) -> bytes:
    return hashlib.sha256(key_id.encode("utf-8")).digest()[:8]


def encode_and_sign_release_token(
    *,
    release_scope: str,
    exam_id: int,
    centre_id: int,
    registry_version: int,
    package_id: int,
    package_version: int,
    package_hash_hex: str,
    merkle_root_hex: str,
    certificate_hash_hex: str,
    release_request_id: int,
    window_start_ts: int,
    expires_at_ts: int,
    issuer_key_id: str,
    signing_key: Ed25519PrivateKey,
    nonce: bytes | None = None,
) -> tuple[bytes, str]:
    """
    Encode and Ed25519-sign a compact binary offline/online release token (exact size: 178 bytes).
    Returns `(token_bytes, token_nonce_hex)`.
    """
    scope_code = SCOPE_TO_CODE.get(release_scope)
    if scope_code is None:
        raise ValueError(f"Unsupported release_scope: {release_scope}")

    actual_nonce = nonce if nonce is not None else os.urandom(16)
    if len(actual_nonce) != 16:
        raise ValueError("Token nonce must be 16 bytes (128 bits).")

    pkg_prefix = bytes.fromhex(package_hash_hex)[:16]
    root_prefix = bytes.fromhex(merkle_root_hex)[:16]
    cert_prefix = bytes.fromhex(certificate_hash_hex)[:16]
    if len(pkg_prefix) != 16 or len(root_prefix) != 16 or len(cert_prefix) != 16:
        raise ValueError("Hashes must be at least 16 bytes.")

    key_digest = compute_key_id_digest(issuer_key_id)

    payload_bytes = struct.pack(
        TOKEN_PAYLOAD_FMT,
        TOKEN_MAGIC,
        TOKEN_VERSION,
        scope_code,
        int(exam_id),
        int(centre_id),
        int(registry_version),
        int(package_id),
        int(package_version),
        pkg_prefix,
        root_prefix,
        cert_prefix,
        int(release_request_id),
        int(window_start_ts),
        int(expires_at_ts),
        actual_nonce,
        key_digest,
    )
    signature = signing_key.sign(TOKEN_SIGNING_DOMAIN + payload_bytes)
    token_bytes = payload_bytes + signature
    if len(token_bytes) > MAX_TOKEN_BYTES:
        raise ReleaseTokenError(f"Serialized token size {len(token_bytes)} exceeds {MAX_TOKEN_BYTES} bytes.")
    return token_bytes, actual_nonce.hex()


def parse_and_verify_release_token(
    token_bytes: bytes,
    *,
    public_key: Ed25519PublicKey,
    expected_issuer_key_id: str | None = None,
) -> ParsedReleaseToken:
    """
    Parse a compact binary release token and strictly verify its Ed25519 signature
    and structural bounds before trusting any decoded fields.
    """
    if len(token_bytes) > MAX_TOKEN_BYTES or len(token_bytes) != EXPECTED_TOKEN_BYTES:
        raise ReleaseTokenError(
            f"Invalid binary release token length {len(token_bytes)} (expected {EXPECTED_TOKEN_BYTES} bytes, max {MAX_TOKEN_BYTES})."
        )

    (
        magic,
        version,
        scope_code,
        exam_id,
        centre_id,
        registry_version,
        package_id,
        package_version,
        pkg_prefix,
        root_prefix,
        cert_prefix,
        release_request_id,
        window_start_ts,
        expires_at_ts,
        token_nonce,
        key_digest,
        signature,
    ) = struct.unpack(TOKEN_STRUCT_FMT, token_bytes)

    if magic != TOKEN_MAGIC or version != TOKEN_VERSION:
        raise ReleaseTokenError("Invalid release token magic or version header.")

    release_scope = CODE_TO_SCOPE.get(scope_code)
    if release_scope is None:
        raise ReleaseTokenError("Invalid release token scope code.")

    if expected_issuer_key_id is not None:
        expected_digest = compute_key_id_digest(expected_issuer_key_id)
        if not hmac.compare_digest(key_digest, expected_digest):
            raise ReleaseTokenError("Release token issuer key identifier mismatch.")

    payload_bytes = token_bytes[:EXPECTED_PAYLOAD_BYTES]
    try:
        public_key.verify(signature, TOKEN_SIGNING_DOMAIN + payload_bytes)
    except InvalidSignature as exc:
        raise ReleaseTokenError("Release token Ed25519 signature verification failed.") from exc

    return ParsedReleaseToken(
        token_version=version,
        release_scope=release_scope,
        exam_id=exam_id,
        centre_id=centre_id,
        registry_version=registry_version,
        package_id=package_id,
        package_version=package_version,
        package_hash_prefix=pkg_prefix,
        merkle_root_prefix=root_prefix,
        cert_hash_prefix=cert_prefix,
        release_request_id=release_request_id,
        window_start_ts=window_start_ts,
        expires_at_ts=expires_at_ts,
        token_nonce=token_nonce,
        key_id_digest=key_digest,
        signature=signature,
        raw_bytes=token_bytes,
    )
