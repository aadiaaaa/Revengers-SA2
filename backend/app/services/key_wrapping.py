from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AssignmentRegistry,
    Centre,
    CentreKeyEnvelope,
    EncryptedPackage,
    Paper,
)
from app.services.crypto_vault import (
    CryptoVerificationError,
    decrypt_aes_gcm,
    encrypt_aes_gcm,
    generate_nonce_96bit,
)
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.key_manager import KeyProvider, compute_centre_credential_hash, get_key_provider


class KeyWrapError(Exception):
    """Raised when centre X25519 key wrapping or unwrapping fails."""


def _centre_dir(centre_code: str, vaults_dir: str | Path | None = None) -> Path:
    root = Path(vaults_dir or settings.centre_vaults_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / centre_code).resolve()
    if root not in target.parents:
        raise KeyWrapError("Invalid centre code vault path.")
    target.mkdir(parents=True, exist_ok=True)
    return target


def provision_centre_x25519_keypair(
    centre: Centre,
    *,
    vaults_dir: str | Path | None = None,
) -> tuple[str, str]:
    """
    Ensure centre has an X25519 keypair.
    Private key is stored ONLY in the centre's isolated local vault directory (never in PostgreSQL).
    Public key (base64 raw 32 bytes) and SHA-256 fingerprint are returned for DB registration.
    """
    c_dir = _centre_dir(centre.code, vaults_dir)
    priv_path = c_dir / "device_x25519.pem"

    if priv_path.exists():
        loaded = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
        if not isinstance(loaded, X25519PrivateKey):
            raise KeyWrapError(f"Stored centre key for {centre.code} is not X25519.")
        priv = loaded
    else:
        priv = X25519PrivateKey.generate()
        priv_pem = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        priv_path.write_bytes(priv_pem)

    pub_raw = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    pub_b64 = base64.b64encode(pub_raw).decode("ascii")
    fingerprint = hashlib.sha256(pub_raw).hexdigest()

    centre.x25519_public_key_b64 = pub_b64
    centre.key_fingerprint = fingerprint
    return pub_b64, fingerprint


def load_local_centre_x25519_private_key(
    centre_code: str,
    *,
    vaults_dir: str | Path | None = None,
) -> X25519PrivateKey:
    c_dir = _centre_dir(centre_code, vaults_dir)
    priv_path = c_dir / "device_x25519.pem"
    if not priv_path.exists():
        raise KeyWrapError(f"Local X25519 device key not provisioned for centre {centre_code}.")
    loaded = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
    if not isinstance(loaded, X25519PrivateKey):
        raise KeyWrapError("Stored local device key is not X25519.")
    return loaded


def build_envelope_binding_aad(
    *,
    exam_id: int,
    centre_id: int,
    paper_id: int,
    package_id: int,
    package_hash: str,
    registry_id: int,
    registry_version: int,
    merkle_root: str,
) -> dict[str, Any]:
    return {
        "purpose": "ghost-paper-2.0-centre-key-wrap-v1",
        "exam_id": int(exam_id),
        "centre_id": int(centre_id),
        "paper_id": int(paper_id),
        "package_id": int(package_id),
        "package_hash": str(package_hash).lower(),
        "registry_id": int(registry_id),
        "registry_version": int(registry_version),
        "merkle_root": str(merkle_root).lower(),
    }


def _derive_wrap_kek(shared_secret: bytes, aad_bytes: bytes, eph_pub_raw: bytes, recipient_pub_raw: bytes) -> bytes:
    salt = hashlib.sha256(b"GHOST-PAPER-WRAP-SALT-V1\x00" + eph_pub_raw + recipient_pub_raw).digest()
    info = b"GHOST-PAPER-WRAP-KEK-V1\x00" + hashlib.sha256(aad_bytes).digest()
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=info,
    ).derive(shared_secret)


def wrap_centre_key_envelope(
    *,
    centre: Centre,
    paper: Paper,
    package: EncryptedPackage,
    registry: AssignmentRegistry,
    expires_at: datetime,
    key_provider: KeyProvider | None = None,
) -> dict[str, Any]:
    """
    Derive the ephemeral Feature 2 centre key in memory and wrap it using
    X25519 ephemeral-static ECDH + HKDF-SHA256 + AES-256-GCM bound to exam,
    centre, paper, package, and Merkle registry context.
    """
    if not centre.x25519_public_key_b64 or not centre.key_fingerprint:
        raise KeyWrapError(f"Centre {centre.code} lacks a provisioned X25519 public key.")

    kp = key_provider or get_key_provider()
    cred_hash = compute_centre_credential_hash(centre)
    centre_key = kp.derive_centre_encryption_key(
        exam_id=package.exam_id,
        centre_id=centre.id,
        centre_credential_hash=cred_hash,
        key_version=1,
    )

    recipient_pub_raw = base64.b64decode(centre.x25519_public_key_b64, validate=True)
    recipient_pub = X25519PublicKey.from_public_bytes(recipient_pub_raw)

    eph_priv = X25519PrivateKey.generate()
    eph_pub_raw = eph_priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    shared = eph_priv.exchange(recipient_pub)

    binding_aad = build_envelope_binding_aad(
        exam_id=package.exam_id,
        centre_id=centre.id,
        paper_id=paper.id,
        package_id=package.id,
        package_hash=package.package_hash,
        registry_id=registry.id,
        registry_version=registry.registry_version,
        merkle_root=registry.merkle_root,
    )
    aad_bytes = canonical_json_bytes(binding_aad)
    kek = _derive_wrap_kek(shared, aad_bytes, eph_pub_raw, recipient_pub_raw)

    nonce = generate_nonce_96bit()
    wrapped = encrypt_aes_gcm(kek, centre_key, aad_bytes, nonce=nonce)

    # Clear sensitive key material from locals promptly
    del centre_key, shared, kek

    envelope_obj = {
        "exam_id": package.exam_id,
        "centre_id": centre.id,
        "paper_id": paper.id,
        "package_id": package.id,
        "registry_id": registry.id,
        "recipient_key_fingerprint": centre.key_fingerprint,
        "ephemeral_public_key_b64": base64.b64encode(eph_pub_raw).decode("ascii"),
        "wrap_nonce_b64": wrapped.nonce_b64,
        "wrapped_key_ciphertext_b64": wrapped.ciphertext_b64,
        "wrapped_key_tag_b64": wrapped.tag_b64,
        "binding_aad": binding_aad,
        "expires_at": expires_at,
    }
    hash_input = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in envelope_obj.items()}
    envelope_obj["envelope_hash"] = sha256_hex(canonical_json_bytes(hash_input))
    return envelope_obj


def unwrap_centre_key_envelope(
    *,
    envelope: dict[str, Any],
    centre_private_key: X25519PrivateKey,
    expected_exam_id: int,
    expected_centre_id: int,
    expected_paper_id: int,
    expected_package_id: int,
    expected_package_hash: str,
    expected_registry_id: int,
    expected_registry_version: int,
    expected_merkle_root: str,
    now: datetime | None = None,
) -> bytes:
    """
    Unwrap a centre-specific key envelope using the centre's local X25519 private key.
    Verifies key fingerprint, expiration, and strict AES-256-GCM AAD context binding.
    """
    check_now = now or datetime.now(timezone.utc)
    exp_raw = envelope.get("expires_at")
    exp_dt = datetime.fromisoformat(exp_raw) if isinstance(exp_raw, str) else exp_raw
    if exp_dt is None or check_now > exp_dt:
        raise KeyWrapError("Centre key envelope has expired.")

    pub_raw = centre_private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    local_fp = hashlib.sha256(pub_raw).hexdigest()
    if envelope.get("recipient_key_fingerprint") != local_fp:
        raise KeyWrapError("Centre key envelope recipient fingerprint does not match local centre key.")

    expected_aad = build_envelope_binding_aad(
        exam_id=expected_exam_id,
        centre_id=expected_centre_id,
        paper_id=expected_paper_id,
        package_id=expected_package_id,
        package_hash=expected_package_hash,
        registry_id=expected_registry_id,
        registry_version=expected_registry_version,
        merkle_root=expected_merkle_root,
    )
    if envelope.get("binding_aad") != expected_aad:
        raise KeyWrapError("Centre key envelope binding context mismatch.")

    aad_bytes = canonical_json_bytes(expected_aad)
    eph_pub_raw = base64.b64decode(envelope["ephemeral_public_key_b64"], validate=True)
    eph_pub = X25519PublicKey.from_public_bytes(eph_pub_raw)
    shared = centre_private_key.exchange(eph_pub)
    kek = _derive_wrap_kek(shared, aad_bytes, eph_pub_raw, pub_raw)

    nonce = base64.b64decode(envelope["wrap_nonce_b64"], validate=True)
    ciphertext = base64.b64decode(envelope["wrapped_key_ciphertext_b64"], validate=True)
    tag = base64.b64decode(envelope["wrapped_key_tag_b64"], validate=True)

    try:
        return decrypt_aes_gcm(kek, nonce, ciphertext, tag, aad_bytes)
    except CryptoVerificationError as exc:
        raise KeyWrapError(f"Centre key envelope unwrap failed: {exc}") from exc


def ensure_centre_keys_and_envelopes_for_registry(
    db: Session,
    registry: AssignmentRegistry,
    *,
    expires_at: datetime | None = None,
    vaults_dir: str | Path | None = None,
) -> int:
    """
    Provision X25519 keys for all centres in `registry` (if missing) and create
    wrapped `CentreKeyEnvelope` rows for each centre's committed package.
    """
    exp = expires_at or (datetime.now(timezone.utc) + timedelta(days=7))
    kp = get_key_provider()

    papers = list(db.scalars(select(Paper).where(Paper.job_id == registry.job_id)).all())
    paper_by_centre = {p.centre_id: p for p in papers}
    centre_ids = list(paper_by_centre.keys())

    centres = list(db.scalars(select(Centre).where(Centre.id.in_(centre_ids)).order_by(Centre.id)).all())
    for c in centres:
        if not c.x25519_public_key_b64 or not c.key_fingerprint:
            provision_centre_x25519_keypair(c, vaults_dir=vaults_dir)

    paper_ids = [p.id for p in papers]
    pkgs = list(
        db.scalars(
            select(EncryptedPackage)
            .where(EncryptedPackage.paper_id.in_(paper_ids))
            .order_by(EncryptedPackage.paper_id.asc(), EncryptedPackage.package_version.desc())
        ).all()
    )
    latest_pkg_by_paper: dict[int, EncryptedPackage] = {}
    for pkg in pkgs:
        if pkg.paper_id not in latest_pkg_by_paper:
            latest_pkg_by_paper[pkg.paper_id] = pkg

    existing_pkg_ids = set(
        db.scalars(
            select(CentreKeyEnvelope.package_id).where(CentreKeyEnvelope.registry_id == registry.id)
        ).all()
    )

    created = 0
    for c in centres:
        p = paper_by_centre[c.id]
        pkg = latest_pkg_by_paper.get(p.id)
        if pkg is None or pkg.id in existing_pkg_ids:
            continue
        env_data = wrap_centre_key_envelope(
            centre=c,
            paper=p,
            package=pkg,
            registry=registry,
            expires_at=exp,
            key_provider=kp,
        )
        db.add(CentreKeyEnvelope(**env_data))
        created += 1

    db.commit()
    return created
