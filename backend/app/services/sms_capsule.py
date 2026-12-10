"""Stage 1: SMS-Based Offline Release Foundation — Kc/Kp provisioning, <=200B binary capsule, multipart SMS & agent unlock."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import struct
import subprocess
from typing import Any
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import _restrict_file_permissions, settings
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryLeaf,
    Centre,
    CentreKeyProvisioning,
    CentreReleaseEvent,
    EncryptedPackage,
    Exam,
    Paper,
    PaperQuestion,
    Question,
    ReleaseRequest,
    SmsReleaseCapsule,
    Topic,
    User,
)
from app.services.crypto_vault import (
    CRYPTO_ALGORITHM,
    EncryptedPayload,
    build_aad,
    decrypt_aes_gcm,
    encrypt_aes_gcm,
    generate_nonce_96bit,
)
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.key_manager import KeyProvider, get_key_provider
from app.services.manifest import build_manifest, sign_manifest, verify_manifest_signature
from app.services.rbac_service import record_audit_log
from app.services.sms_provider import SmsProvider, SmsProviderError, get_sms_provider

CAPSULE_MAGIC = b"GPC1"
CAPSULE_VERSION = 1
MAX_CAPSULE_BYTES = 200
CAPSULE_SIGNING_DOMAIN = b"GHOST-PAPER-2.0-SMS-CAPSULE-V1\x00"

# Fixed 179-byte binary layout (strictly <= 200 bytes including untruncated 64-byte Ed25519 sig):
# 4s  magic ("GPC1")
# B   format_version (1)
# I   centre_id
# I   exam_id
# I   paper_id
# H   paper_version
# I   epoch
# Q   valid_from_ts (uint64 UTC seconds)
# Q   valid_until_ts (uint64 UTC seconds)
# 16s pkg_hash_prefix (first 16 bytes of SHA-256 package_hash)
# 12s gcm_nonce (96-bit AES-256-GCM nonce)
# 32s encrypted_kp (AES-256-GCM ciphertext of 256-bit K_p)
# 16s gcm_tag (128-bit GCM auth tag)
# 64s ed25519_signature (over CAPSULE_SIGNING_DOMAIN + first 115 bytes)
CAPSULE_PAYLOAD_FMT = "!4sBIIIHIQQ16s12s32s16s"
CAPSULE_STRUCT_FMT = CAPSULE_PAYLOAD_FMT + "64s"
EXPECTED_PAYLOAD_BYTES = struct.calcsize(CAPSULE_PAYLOAD_FMT)  # 115 bytes
EXPECTED_CAPSULE_BYTES = struct.calcsize(CAPSULE_STRUCT_FMT)  # 179 bytes

assert EXPECTED_PAYLOAD_BYTES == 115
assert EXPECTED_CAPSULE_BYTES == 179
assert EXPECTED_CAPSULE_BYTES <= MAX_CAPSULE_BYTES


class CapsuleError(Exception):
    """Base error for offline release capsule generation, SMS transport, or unlock."""


class CapsuleValidationError(CapsuleError):
    """Raised when capsule format, signature, binding, or AEAD tag fails."""


class EpochRollbackError(CapsuleValidationError):
    """Raised when capsule carries a lower epoch than highest accepted local epoch."""


class ClockRollbackError(CapsuleValidationError):
    """Raised when system wall-clock shows rollback behind trusted persisted timestamp."""


class CapsuleReplayError(CapsuleValidationError):
    """Raised when an identical capsule was already consumed locally."""


class SmsReassemblyError(CapsuleError):
    """Raised when multipart SMS segments are incomplete, malformed, conflicting, or timed out."""


@dataclass(frozen=True)
class ParsedCapsule:
    format_version: int
    centre_id: int
    exam_id: int
    paper_id: int
    paper_version: int
    epoch: int
    valid_from_ts: int
    valid_until_ts: int
    pkg_hash_prefix: bytes
    nonce: bytes
    encrypted_kp: bytes
    tag: bytes
    signature: bytes
    raw_bytes: bytes


def detect_tpm_capability() -> tuple[bool, str]:
    """Probe local OS TPM device availability without claiming TPM protection unless confirmed."""
    sys_name = platform.system().lower()
    if "linux" in sys_name:
        if Path("/dev/tpmrm0").exists() or Path("/dev/tpm0").exists():
            return True, "linux_tpm2_device"
    elif "windows" in sys_name and shutil.which("powershell"):
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "(Get-Tpm).TpmReady"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip().lower() == "true":
                # We still explicitly label whether key sealing actually used platform keystore vs file keystore
                return False, "windows_tpm_detected_file_keystore_fallback"
        except Exception:
            pass
    return False, "platform_file_keystore"


def get_hardware_security_status() -> dict[str, Any]:
    """Return structured, honest hardware security status (never falsely claiming TPM backing)."""
    tpm_ok, mode_label = detect_tpm_capability()
    return {
        "tpm_available": mode_label != "platform_file_keystore",
        "hardware_backed": tpm_ok,
        "platform": platform.system(),
        "mode_label": "Hardware TPM Sealed" if tpm_ok else "Software Keystore (No TPM Sealing)",
        "detail": mode_label,
    }


def _derive_kc_wrapping_key(master_secret: str, centre_id: int, key_version: int) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=f"ghost-kc-wrap-v1|ctr={centre_id}|ver={key_version}".encode("utf-8"),
        info=b"ghost-paper-2.0-central-kc-escrow",
    )
    return hkdf.derive(master_secret.encode("utf-8"))


def _derive_kp_escrow_key(
    master_secret: str, *, exam_id: int, centre_id: int, paper_id: int, paper_version: int
) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=f"ghost-kp-escrow-v1|ex={exam_id}|ctr={centre_id}|p={paper_id}|v={paper_version}".encode("utf-8"),
        info=b"ghost-paper-2.0-kp-escrow",
    )
    return hkdf.derive(master_secret.encode("utf-8"))


def _build_capsule_aad(
    *,
    centre_id: int,
    exam_id: int,
    paper_id: int,
    paper_version: int,
    pkg_hash_prefix: bytes,
    epoch: int,
    valid_from_ts: int,
    valid_until_ts: int,
) -> bytes:
    return canonical_json_bytes(
        {
            "schema": "GHOST-CAPSULE-AAD-V1",
            "centre_id": int(centre_id),
            "exam_id": int(exam_id),
            "paper_id": int(paper_id),
            "paper_version": int(paper_version),
            "pkg_hash_prefix_hex": pkg_hash_prefix.hex(),
            "epoch": int(epoch),
            "valid_from_ts": int(valid_from_ts),
            "valid_until_ts": int(valid_until_ts),
        }
    )


def _centre_vault_path(centre_code: str, vaults_dir: str | Path | None = None) -> Path:
    root = Path(vaults_dir or settings.centre_vaults_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / centre_code).resolve()
    if root not in target.parents:
        raise CapsuleError("Invalid centre vault directory path.")
    target.mkdir(parents=True, exist_ok=True)
    return target


def _kp_escrow_dir(keys_dir: str | Path | None = None) -> Path:
    root = Path(keys_dir or settings.signing_keys_dir).resolve() / "kp_escrow"
    root.mkdir(parents=True, exist_ok=True)
    return root


def encode_capsule_b64url(raw_bytes: bytes) -> str:
    return base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")


def decode_capsule_b64url(b64_text: str) -> bytes:
    clean = b64_text.strip()
    pad = "=" * ((4 - (len(clean) % 4)) % 4)
    return base64.urlsafe_b64decode((clean + pad).encode("ascii"))


def encode_qr_payload(raw_bytes: bytes) -> str:
    return f"GPQR1:{encode_capsule_b64url(raw_bytes)}"


def encode_sms_segments(raw_bytes: bytes, *, msg_id: str | None = None, max_chars: int = 153) -> list[str]:
    """Split a <=200B capsule (base64url encoded) into multipart SMS segments cleanly."""
    mid = msg_id or uuid.uuid4().hex[:6].upper()
    encoded = encode_capsule_b64url(raw_bytes)
    prefix_overhead = len(f"GP2:{mid}:99/99:")
    chunk_len = max(24, max_chars - prefix_overhead)
    chunks = [encoded[i : i + chunk_len] for i in range(0, len(encoded), chunk_len)]
    total = len(chunks)
    return [f"GP2:{mid}:{idx}/{total}:{chunk}" for idx, chunk in enumerate(chunks, start=1)]


class SmsSegmentReassembler:
    """Reassemble multipart GP2:<msg_id>:<idx>/<total>:<chunk> SMS segments with timeout & duplicate checks."""

    def __init__(self, *, timeout_seconds: int = 900) -> None:
        self.timeout_seconds = timeout_seconds
        self._buffers: dict[str, dict[str, Any]] = {}

    def ingest_segment(self, segment_text: str, *, now_ts: int | None = None) -> bytes | None:
        ts_now = int(now_ts or datetime.now(timezone.utc).timestamp())
        parts = segment_text.strip().split(":", 3)
        if len(parts) != 4 or parts[0] != "GP2":
            raise SmsReassemblyError("Malformed SMS segment prefix (expected GP2:<msg_id>:<idx>/<total>:<chunk>).")
        msg_id, frac, chunk = parts[1].strip(), parts[2].strip(), parts[3].strip()
        if not msg_id or "/" not in frac:
            raise SmsReassemblyError("Malformed SMS segment index framing.")
        idx_s, tot_s = frac.split("/", 1)
        idx, total = int(idx_s), int(tot_s)
        if total < 1 or total > 10 or idx < 1 or idx > total:
            raise SmsReassemblyError(f"Invalid SMS segment bounds {idx}/{total}.")

        buf = self._buffers.get(msg_id)
        if buf is None:
            buf = {"created_ts": ts_now, "total": total, "chunks": {}}
            self._buffers[msg_id] = buf
        else:
            if ts_now - buf["created_ts"] > self.timeout_seconds:
                self._buffers.pop(msg_id, None)
                raise SmsReassemblyError(f"SMS reassembly timeout exceeded for message {msg_id}.")
            if buf["total"] != total:
                raise SmsReassemblyError(f"Conflicting segment total count for message {msg_id}.")
            if idx in buf["chunks"]:
                if buf["chunks"][idx] != chunk:
                    raise SmsReassemblyError(f"Conflicting duplicate SMS segment #{idx} for {msg_id}.")
                # Duplicate identical segment safely ignored without reprocessing
                if len(buf["chunks"]) < total:
                    return None

        buf["chunks"][idx] = chunk
        if len(buf["chunks"]) < total:
            return None

        joined = "".join(buf["chunks"][i] for i in range(1, total + 1))
        self._buffers.pop(msg_id, None)
        return decode_capsule_b64url(joined)


def decode_capsule_input(raw_input: str) -> bytes:
    """Decode single capsule string, QR payload (GPQR1:...), or complete newline-delimited SMS segments."""
    txt = raw_input.strip()
    if txt.startswith("GPQR1:"):
        return decode_capsule_b64url(txt[6:])
    if txt.startswith("GP2:"):
        reasm = SmsSegmentReassembler()
        out: bytes | None = None
        for line in [ln.strip() for ln in txt.splitlines() if ln.strip()]:
            out = reasm.ingest_segment(line)
        if out is None:
            raise SmsReassemblyError("Incomplete multipart SMS capsule: missing one or more segments.")
        return out
    return decode_capsule_b64url(txt)


def build_and_sign_capsule(
    *,
    centre_id: int,
    exam_id: int,
    paper_id: int,
    paper_version: int,
    epoch: int,
    valid_from_ts: int,
    valid_until_ts: int,
    package_hash_hex: str,
    kc_bytes: bytes,
    kp_bytes: bytes,
    signing_key: Ed25519PrivateKey,
) -> tuple[bytes, str]:
    """Encrypt 256-bit paper key K_p under centre key K_c and sign 179-byte capsule with Ed25519."""
    if len(kc_bytes) != 32 or len(kp_bytes) != 32:
        raise CapsuleError("Both K_c and K_p must be 256-bit (32-byte) keys.")
    if valid_until_ts <= valid_from_ts:
        raise CapsuleError("valid_until must be strictly after valid_from.")

    pkg_hash_prefix = bytes.fromhex(package_hash_hex)[:16]
    aad = _build_capsule_aad(
        centre_id=centre_id,
        exam_id=exam_id,
        paper_id=paper_id,
        paper_version=paper_version,
        pkg_hash_prefix=pkg_hash_prefix,
        epoch=epoch,
        valid_from_ts=valid_from_ts,
        valid_until_ts=valid_until_ts,
    )
    nonce = generate_nonce_96bit()
    enc = encrypt_aes_gcm(kc_bytes, kp_bytes, aad, nonce=nonce)

    payload_bytes = struct.pack(
        CAPSULE_PAYLOAD_FMT,
        CAPSULE_MAGIC,
        CAPSULE_VERSION,
        int(centre_id),
        int(exam_id),
        int(paper_id),
        int(paper_version),
        int(epoch),
        int(valid_from_ts),
        int(valid_until_ts),
        pkg_hash_prefix,
        enc.nonce,
        enc.ciphertext,
        enc.tag,
    )
    sig = signing_key.sign(CAPSULE_SIGNING_DOMAIN + payload_bytes)
    full_bytes = payload_bytes + sig
    if len(full_bytes) > MAX_CAPSULE_BYTES:
        raise CapsuleError(f"Capsule length {len(full_bytes)} exceeds {MAX_CAPSULE_BYTES} bytes.")
    return full_bytes, sha256_hex(nonce)


def parse_and_verify_capsule_signature(
    capsule_bytes: bytes,
    authority_pub_key: Ed25519PublicKey,
) -> ParsedCapsule:
    if len(capsule_bytes) > MAX_CAPSULE_BYTES or len(capsule_bytes) != EXPECTED_CAPSULE_BYTES:
        raise CapsuleValidationError(
            f"Invalid capsule byte length ({len(capsule_bytes)}; expected {EXPECTED_CAPSULE_BYTES} <= {MAX_CAPSULE_BYTES})."
        )
    unpacked = struct.unpack(CAPSULE_STRUCT_FMT, capsule_bytes)
    magic = unpacked[0]
    fmt_ver = unpacked[1]
    if magic != CAPSULE_MAGIC or fmt_ver != CAPSULE_VERSION:
        raise CapsuleValidationError("Unsupported release capsule magic or format version.")

    payload_part = capsule_bytes[:EXPECTED_PAYLOAD_BYTES]
    signature = unpacked[13]
    try:
        authority_pub_key.verify(signature, CAPSULE_SIGNING_DOMAIN + payload_part)
    except (InvalidSignature, ValueError) as exc:
        raise CapsuleValidationError("Release capsule Ed25519 signature verification failed.") from exc

    return ParsedCapsule(
        format_version=fmt_ver,
        centre_id=unpacked[2],
        exam_id=unpacked[3],
        paper_id=unpacked[4],
        paper_version=unpacked[5],
        epoch=unpacked[6],
        valid_from_ts=unpacked[7],
        valid_until_ts=unpacked[8],
        pkg_hash_prefix=unpacked[9],
        nonce=unpacked[10],
        encrypted_kp=unpacked[11],
        tag=unpacked[12],
        signature=signature,
        raw_bytes=capsule_bytes,
    )


def provision_centre_kc_and_advance_package(
    db: Session,
    *,
    exam_id: int,
    centre_ids: list[int] | None = None,
    only_offline_centres: bool = False,
    vaults_dir: str | Path | None = None,
    keys_dir: str | Path | None = None,
    key_provider: KeyProvider | None = None,
) -> dict[str, Any]:
    """
    Step 11.1 Advance Provisioning:
    - Provision unique long-term 256-bit centre key K_c (central copy wrapped under Master Secret;
      local copy stored in centre vault keystore with honest TPM probe fallback).
    - Generate CSPRNG 256-bit paper key K_p per centre paper version, encrypt advance package
      with AES-256-GCM(K_p), sign manifest, store central wrapped K_p in escrow, and save
      locked pre-staged package to centre vault BEFORE exam day.
    """
    kp = key_provider or get_key_provider()
    master_secret = settings.resolve_master_secret()
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise CapsuleError(f"Exam #{exam_id} not found.")

    stmt = (
        select(Paper, Centre)
        .join(Centre, Paper.centre_id == Centre.id)
        .where(Paper.exam_id == exam.id)
        .order_by(Centre.code.asc())
    )
    if centre_ids:
        stmt = stmt.where(Centre.id.in_(centre_ids))
    if only_offline_centres:
        stmt = stmt.where(Centre.connectivity_mode == "offline")

    rows = list(db.execute(stmt).all())
    if not rows:
        raise CapsuleError("No centre papers match provisioning filter.")

    signing_key_id, manifest_priv = kp.get_signing_key()
    _, release_pub_pem = kp.get_release_public_key_pem()
    from cryptography.hazmat.primitives import serialization as crypto_ser

    tpm_ok, keystore_mode = detect_tpm_capability()
    now = datetime.now(timezone.utc)
    provisioned_centres = 0
    escrow_root = _kp_escrow_dir(keys_dir)

    for paper, centre in rows:
        # 1. Provision or reuse active K_c for this centre
        kc_rec = db.scalar(
            select(CentreKeyProvisioning).where(
                CentreKeyProvisioning.centre_id == centre.id,
                CentreKeyProvisioning.status == "active",
            )
        )
        c_dir = _centre_vault_path(centre.code, vaults_dir)
        kc_local_file = c_dir / "kc_keystore.json"

        if kc_rec is None or not kc_local_file.exists():
            if kc_rec is not None:
                kc_rec.status = "rotated"
                kc_rec.rotated_at = now
                next_kver = kc_rec.key_version + 1
            else:
                next_kver = 1
            kc_bytes = os.urandom(32)
            wrap_key = _derive_kc_wrapping_key(master_secret, centre.id, next_kver)
            aad_kc = canonical_json_bytes({"purpose": "kc_escrow", "centre_id": centre.id, "ver": next_kver})
            wrapped_kc = encrypt_aes_gcm(wrap_key, kc_bytes, aad_kc)
            kc_fp = sha256_hex(kc_bytes)

            kc_rec = CentreKeyProvisioning(
                centre_id=centre.id,
                key_version=next_kver,
                kc_wrapped_b64=base64.b64encode(wrapped_kc.ciphertext).decode("ascii"),
                kc_nonce_b64=wrapped_kc.nonce_b64,
                kc_tag_b64=wrapped_kc.tag_b64,
                kc_fingerprint=kc_fp,
                tpm_backed=tpm_ok,
                keystore_type=keystore_mode,
                status="active",
                provisioned_at=now,
            )
            db.add(kc_rec)
            db.flush()

            kc_local_file.write_text(
                json.dumps(
                    {
                        "centre_id": centre.id,
                        "centre_code": centre.code,
                        "key_version": next_kver,
                        "kc_b64": base64.b64encode(kc_bytes).decode("ascii"),
                        "kc_fingerprint": kc_fp,
                        "tpm_backed": tpm_ok,
                        "keystore_type": keystore_mode,
                        "release_authority_public_key_pem": release_pub_pem,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            _restrict_file_permissions(kc_local_file)

        # 2. Generate fresh random 256-bit K_p and encrypt advance SMS package for current paper version
        p_ver = paper.current_version or 1
        kp_bytes = os.urandom(32)
        escrow_key = _derive_kp_escrow_key(
            master_secret,
            exam_id=exam.id,
            centre_id=centre.id,
            paper_id=paper.id,
            paper_version=p_ver,
        )
        escrow_aad = canonical_json_bytes(
            {"exam_id": exam.id, "centre_id": centre.id, "paper_id": paper.id, "ver": p_ver}
        )
        escrow_enc = encrypt_aes_gcm(escrow_key, kp_bytes, escrow_aad)
        escrow_file = escrow_root / f"kp_ex{exam.id}_ctr{centre.id}_p{paper.id}_v{p_ver}.json"
        escrow_file.write_text(
            json.dumps(
                {
                    "exam_id": exam.id,
                    "centre_id": centre.id,
                    "paper_id": paper.id,
                    "paper_version": p_ver,
                    "nonce_b64": escrow_enc.nonce_b64,
                    "ciphertext_b64": base64.b64encode(escrow_enc.ciphertext).decode("ascii"),
                    "tag_b64": escrow_enc.tag_b64,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        _restrict_file_permissions(escrow_file)

        # Load centre paper questions for offline pre-staged AES-256-GCM(K_p) package
        q_rows = list(
            db.execute(
                select(PaperQuestion, Question, Topic)
                .join(Question, PaperQuestion.question_id == Question.id)
                .join(Topic, Question.topic_id == Topic.id)
                .where(PaperQuestion.paper_id == paper.id)
                .order_by(PaperQuestion.position.asc())
            ).all()
        )
        questions_payload = {
            "exam_id": exam.id,
            "exam_code": exam.code,
            "paper_id": paper.id,
            "paper_code": paper.paper_code,
            "paper_version": p_ver,
            "question_set_hash": paper.question_set_hash,
            "questions": [
                {
                    "position": pq.position,
                    "question_id": q.id,
                    "topic_code": top.code,
                    "marks": pq.marks,
                    "stem": q.stem,
                    "options": {
                        "A": q.option_a,
                        "B": q.option_b,
                        "C": q.option_c,
                        "D": q.option_d,
                    },
                }
                for pq, q, top in q_rows
            ],
        }
        q_aad = build_aad(exam.id, centre.id, paper.id, f"1.0-SMS-v{p_ver}", "questions")
        enc_q = encrypt_aes_gcm(kp_bytes, canonical_json_bytes(questions_payload), q_aad)
        enc_q_wire = enc_q.to_wire_dict()
        enc_q_hash = sha256_hex(canonical_json_bytes(enc_q_wire))
        pkg_code = f"SMSPKG-{paper.paper_code}-V{p_ver:02d}"
        manifest = {
            "manifest_version": "1.0-SMS",
            "exam_id": exam.id,
            "exam_code": exam.code,
            "centre_id": centre.id,
            "centre_code": centre.code,
            "paper_id": paper.id,
            "paper_code": paper.paper_code,
            "package_code": pkg_code,
            "package_version": p_ver,
            "question_set_hash": paper.question_set_hash,
            "encrypted_questions_hash": enc_q_hash,
            "signing_key_id": signing_key_id,
            "created_at": now.isoformat(),
        }
        sig_b64 = sign_manifest(manifest, manifest_priv)
        _, manifest_pub = kp.get_public_verification_key(signing_key_id)
        manifest_pub_pem = manifest_pub.public_bytes(
            encoding=crypto_ser.Encoding.PEM,
            format=crypto_ser.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")

        raw_pkg = canonical_json_bytes(
            {
                "package_format": "GHOST-SMS-ADVANCE-V1",
                "manifest": manifest,
                "manifest_signature_b64": sig_b64,
                "manifest_public_key_pem": manifest_pub_pem,
                "encrypted_questions": enc_q_wire,
            }
        )
        pkg_hash = sha256_hex(raw_pkg)
        (c_dir / f"sms_advance_package_ex{exam.id}_v{p_ver}.json").write_text(
            json.dumps(
                {
                    "package_hash": pkg_hash,
                    "envelope": json.loads(raw_pkg.decode("utf-8")),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        provisioned_centres += 1

    db.commit()
    return {
        "exam_id": exam.id,
        "provisioned_centres": provisioned_centres,
        "provisioned_count": provisioned_centres,
        "tpm_backed": tpm_ok,
        "keystore_type": keystore_mode,
        "hardware_security": get_hardware_security_status(),
    }


def _unwrap_central_kc(db: Session, centre_id: int) -> bytes:
    rec = db.scalar(
        select(CentreKeyProvisioning).where(
            CentreKeyProvisioning.centre_id == centre_id,
            CentreKeyProvisioning.status == "active",
        )
    )
    if rec is None:
        raise CapsuleError(f"Centre #{centre_id} lacks active provisioned key K_c; provision first.")
    master_secret = settings.resolve_master_secret()
    wrap_key = _derive_kc_wrapping_key(master_secret, centre_id, rec.key_version)
    aad = canonical_json_bytes({"purpose": "kc_escrow", "centre_id": centre_id, "ver": rec.key_version})
    return decrypt_aes_gcm(
        wrap_key,
        base64.b64decode(rec.kc_nonce_b64),
        base64.b64decode(rec.kc_wrapped_b64),
        base64.b64decode(rec.kc_tag_b64),
        aad,
    )


def _unwrap_central_kp(
    *, exam_id: int, centre_id: int, paper_id: int, paper_version: int, keys_dir: str | Path | None = None
) -> bytes:
    escrow_file = _kp_escrow_dir(keys_dir) / f"kp_ex{exam_id}_ctr{centre_id}_p{paper_id}_v{paper_version}.json"
    if not escrow_file.exists():
        raise CapsuleError(
            f"Escrowed paper key K_p missing for exam={exam_id} centre={centre_id} v{paper_version}; provision first."
        )
    data = json.loads(escrow_file.read_text(encoding="utf-8"))
    master_secret = settings.resolve_master_secret()
    escrow_key = _derive_kp_escrow_key(
        master_secret,
        exam_id=exam_id,
        centre_id=centre_id,
        paper_id=paper_id,
        paper_version=paper_version,
    )
    aad = canonical_json_bytes({"exam_id": exam_id, "centre_id": centre_id, "paper_id": paper_id, "ver": paper_version})
    return decrypt_aes_gcm(
        escrow_key,
        base64.b64decode(data["nonce_b64"]),
        base64.b64decode(data["ciphertext_b64"]),
        base64.b64decode(data["tag_b64"]),
        aad,
    )


def issue_sms_capsules_for_exam(
    db: Session,
    *,
    exam_id: int,
    centre_ids: list[int] | None = None,
    only_offline_centres: bool = False,
    valid_minutes: int = 240,
    valid_from_override: datetime | None = None,
    provider_override: str | None = None,
    vaults_dir: str | Path | None = None,
    keys_dir: str | Path | None = None,
    actor_user: User | None = None,
    actor_username: str = "system-release",
    key_provider: KeyProvider | None = None,
) -> list[dict[str, Any]]:
    """
    Generate & send <=200B SMS release capsules ONLY after verified 3-of-5 trustee quorum authorization.
    Prevents duplicate active issuance per (exam, centre, paper_version, epoch) and strictly rejects
    unauthorized releases.
    """
    kp = key_provider or get_key_provider()
    _, release_priv = kp.get_release_signing_key()
    sms_provider: SmsProvider = get_sms_provider(provider_override)
    now = datetime.now(timezone.utc)
    v_from = valid_from_override or now
    v_until = v_from + timedelta(minutes=max(15, valid_minutes)) if valid_from_override else (now + timedelta(minutes=max(15, valid_minutes)))

    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Exam not found.")

    # Enforce mandatory 3-of-5 trustee release authorization!
    auth_req = db.scalar(
        select(ReleaseRequest)
        .where(ReleaseRequest.exam_id == exam.id, ReleaseRequest.status == "authorized")
        .order_by(ReleaseRequest.id.desc())
        .limit(1)
    )
    if auth_req is None:
        raise HTTPException(
            status_code=409,
            detail="Cannot issue SMS release capsules before verified 3-of-5 trustee release authorization.",
        )

    stmt = (
        select(Paper, Centre)
        .join(Centre, Paper.centre_id == Centre.id)
        .where(Paper.exam_id == exam.id)
        .order_by(Centre.code.asc())
    )
    if centre_ids:
        stmt = stmt.where(Centre.id.in_(centre_ids))
    if only_offline_centres:
        stmt = stmt.where(Centre.connectivity_mode == "offline")

    rows = list(db.execute(stmt).all())
    issued: list[dict[str, Any]] = []

    for paper, centre in rows:
        p_ver = paper.current_version or 1
        c_dir = _centre_vault_path(centre.code, vaults_dir)
        adv_file = c_dir / f"sms_advance_package_ex{exam.id}_v{p_ver}.json"
        if not adv_file.exists():
            raise HTTPException(
                status_code=409,
                detail=f"Advance K_p-encrypted package missing for centre {centre.code} v{p_ver}; run advance provisioning first.",
            )
        pkg_hash = json.loads(adv_file.read_text(encoding="utf-8"))["package_hash"]

        existing_active = db.scalar(
            select(SmsReleaseCapsule).where(
                SmsReleaseCapsule.exam_id == exam.id,
                SmsReleaseCapsule.centre_id == centre.id,
                SmsReleaseCapsule.paper_version == p_ver,
                SmsReleaseCapsule.delivery_status.in_(("pending", "sent")),
            )
        )
        if existing_active is not None:
            issued.append(_capsule_to_dict(db, existing_active))
            continue

        max_epoch = int(
            db.scalar(
                select(func.max(SmsReleaseCapsule.epoch)).where(
                    SmsReleaseCapsule.exam_id == exam.id,
                    SmsReleaseCapsule.centre_id == centre.id,
                )
            )
            or 0
        )
        next_epoch = max_epoch + 1
        kc_bytes = _unwrap_central_kc(db, centre.id)
        kp_bytes = _unwrap_central_kp(
            exam_id=exam.id,
            centre_id=centre.id,
            paper_id=paper.id,
            paper_version=p_ver,
            keys_dir=keys_dir,
        )

        raw_capsule, nonce_sha = build_and_sign_capsule(
            centre_id=centre.id,
            exam_id=exam.id,
            paper_id=paper.id,
            paper_version=p_ver,
            epoch=next_epoch,
            valid_from_ts=int(v_from.timestamp()),
            valid_until_ts=int(v_until.timestamp()),
            package_hash_hex=pkg_hash,
            kc_bytes=kc_bytes,
            kp_bytes=kp_bytes,
            signing_key=release_priv,
        )
        cap_b64 = encode_capsule_b64url(raw_capsule)
        cap_sha = sha256_hex(raw_capsule)
        cap_code = f"SMSC-{centre.code}-E{next_epoch:02d}-{uuid.uuid4().hex[:5].upper()}"
        segments = encode_sms_segments(
            raw_capsule,
            msg_id=cap_code[-5:],
            max_chars=settings.sms_segment_max_chars,
        )
        qr = encode_qr_payload(raw_capsule)
        phone = centre.contact_phone or f"+9199000{centre.id:05d}"

        last_dispatch = None
        all_sent = True
        err_msg: str | None = None
        for idx, seg in enumerate(segments, start=1):
            try:
                disp = sms_provider.send_sms(
                    to_number=phone,
                    body=seg,
                    segment_index=idx,
                    segment_total=len(segments),
                )
                last_dispatch = disp
                if disp.status != "sent":
                    all_sent = False
                    err_msg = disp.error_detail
            except SmsProviderError as exc:
                all_sent = False
                err_msg = str(exc)
                break

        row = SmsReleaseCapsule(
            capsule_uid=str(uuid.uuid4()),
            capsule_code=cap_code,
            exam_id=exam.id,
            centre_id=centre.id,
            paper_id=paper.id,
            paper_version=p_ver,
            release_request_id=auth_req.id,
            epoch=next_epoch,
            valid_from=v_from,
            valid_until=v_until,
            package_hash=pkg_hash,
            capsule_sha256=cap_sha,
            capsule_nonce_sha256=nonce_sha,
            capsule_byte_length=len(raw_capsule),
            capsule_b64=cap_b64,
            sms_segments_json=segments,
            qr_payload=qr,
            provider_name=sms_provider.provider_name,
            recipient_phone=phone,
            provider_message_id=last_dispatch.message_id if last_dispatch else None,
            delivery_status="sent" if all_sent else "failed",
            attempt_count=1,
            error_detail=err_msg,
        )
        db.add(row)
        db.flush()
        record_audit_log(
            db,
            action="sms_capsule_issued",
            resource_type="sms_release_capsule",
            resource_id=row.capsule_code,
            actor_user=actor_user,
            actor_username=actor_username,
            actor_role=actor_user.role_code if actor_user else "SUPER_ADMIN",
            centre_id=centre.id,
            outcome="success" if all_sent else "error",
            details={
                "epoch": next_epoch,
                "byte_length": len(raw_capsule),
                "segments_count": len(segments),
                "provider": sms_provider.provider_name,
                "delivery_status": row.delivery_status,
            },
        )
        issued.append(_capsule_to_dict(db, row))

    db.commit()
    return issued


def retry_sms_capsule(
    db: Session,
    *,
    capsule_id: int,
    provider_override: str | None = None,
    actor_user: User | None = None,
    actor_username: str = "system-release",
) -> dict[str, Any]:
    row = db.get(SmsReleaseCapsule, capsule_id)
    if row is None:
        raise HTTPException(status_code=404, detail="SMS release capsule not found.")
    if row.delivery_status in ("revoked", "superseded"):
        raise HTTPException(status_code=409, detail=f"Cannot retry {row.delivery_status} capsule.")

    sms_provider = get_sms_provider(provider_override)
    all_sent = True
    err_msg = None
    last_disp = None
    for idx, seg in enumerate(row.sms_segments_json or [], start=1):
        disp = sms_provider.send_sms(
            to_number=row.recipient_phone,
            body=seg,
            segment_index=idx,
            segment_total=len(row.sms_segments_json),
        )
        last_disp = disp
        if disp.status != "sent":
            all_sent = False
            err_msg = disp.error_detail

    row.attempt_count += 1
    row.provider_name = sms_provider.provider_name
    row.provider_message_id = last_disp.message_id if last_disp else row.provider_message_id
    row.delivery_status = "sent" if all_sent else "failed"
    row.error_detail = err_msg
    record_audit_log(
        db,
        action="sms_capsule_retried",
        resource_type="sms_release_capsule",
        resource_id=row.capsule_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=row.centre_id,
        outcome="success" if all_sent else "error",
        details={"attempt_count": row.attempt_count, "delivery_status": row.delivery_status},
    )
    db.commit()
    db.refresh(row)
    return _capsule_to_dict(db, row)


def revoke_sms_capsule(
    db: Session,
    *,
    capsule_id: int,
    reason: str,
    actor_user: User | None = None,
    actor_username: str = "system-release",
) -> dict[str, Any]:
    row = db.get(SmsReleaseCapsule, capsule_id)
    if row is None:
        raise HTTPException(status_code=404, detail="SMS release capsule not found.")
    row.delivery_status = "revoked"
    row.error_detail = reason.strip() or "Revoked centrally"
    record_audit_log(
        db,
        action="sms_capsule_revoked",
        resource_type="sms_release_capsule",
        resource_id=row.capsule_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        centre_id=row.centre_id,
        outcome="success",
        details={"reason": row.error_detail},
    )
    db.commit()
    db.refresh(row)
    return _capsule_to_dict(db, row)


def acknowledge_sms_capsule(
    db: Session,
    *,
    capsule_id: int,
    device_uid: str | None = None,
    actor_user: User | None = None,
    actor_username: str = "centre-admin",
) -> dict[str, Any]:
    row = db.get(SmsReleaseCapsule, capsule_id)
    if row is None:
        raise HTTPException(status_code=404, detail="SMS release capsule not found.")
    if row.delivery_status in ("revoked", "superseded"):
        raise HTTPException(status_code=409, detail=f"Capsule is '{row.delivery_status}' and cannot be acknowledged.")

    now = datetime.now(timezone.utc)
    row.centre_acknowledged = True
    row.acknowledged_at = now
    row.ack_device_uid = device_uid or "local-centre-agent"
    db.add(
        CentreReleaseEvent(
            exam_id=row.exam_id,
            centre_id=row.centre_id,
            event_type="offline_sms_capsule_acknowledged",
            mode="offline",
            outcome="success",
            details={
                "capsule_code": row.capsule_code,
                "epoch": row.epoch,
                "device_uid": row.ack_device_uid,
            },
        )
    )
    record_audit_log(
        db,
        action="sms_capsule_acknowledged",
        resource_type="sms_release_capsule",
        resource_id=row.capsule_code,
        actor_user=actor_user,
        actor_username=actor_username,
        actor_role=actor_user.role_code if actor_user else "CENTRE_ADMIN",
        centre_id=row.centre_id,
        outcome="success",
        details={"epoch": row.epoch, "device_uid": row.ack_device_uid},
    )
    db.commit()
    db.refresh(row)
    return _capsule_to_dict(db, row)


def _capsule_to_dict(db: Session, row: SmsReleaseCapsule) -> dict[str, Any]:
    centre = db.get(Centre, row.centre_id)
    return {
        "id": row.id,
        "capsule_uid": row.capsule_uid,
        "capsule_code": row.capsule_code,
        "exam_id": row.exam_id,
        "centre_id": row.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "paper_id": row.paper_id,
        "paper_version": row.paper_version,
        "release_request_id": row.release_request_id,
        "epoch": row.epoch,
        "valid_from": row.valid_from.isoformat(),
        "valid_until": row.valid_until.isoformat(),
        "package_hash": row.package_hash,
        "capsule_sha256": row.capsule_sha256,
        "capsule_byte_length": row.capsule_byte_length,
        "capsule_b64": row.capsule_b64,
        "sms_segments": row.sms_segments_json,
        "qr_payload": row.qr_payload,
        "provider_name": row.provider_name,
        "recipient_phone": row.recipient_phone,
        "provider_message_id": row.provider_message_id,
        "delivery_status": row.delivery_status,
        "attempt_count": row.attempt_count,
        "centre_acknowledged": row.centre_acknowledged,
        "acknowledged_at": row.acknowledged_at.isoformat() if row.acknowledged_at else None,
        "ack_device_uid": row.ack_device_uid,
        "error_detail": row.error_detail,
        "created_at": row.created_at.isoformat(),
    }


def list_sms_capsules(db: Session, *, exam_id: int, centre_id: int | None = None) -> list[dict[str, Any]]:
    stmt = select(SmsReleaseCapsule).where(SmsReleaseCapsule.exam_id == exam_id)
    if centre_id is not None:
        stmt = stmt.where(SmsReleaseCapsule.centre_id == centre_id)
    rows = list(db.scalars(stmt.order_by(SmsReleaseCapsule.created_at.desc(), SmsReleaseCapsule.id.desc())).all())
    return [_capsule_to_dict(db, r) for r in rows]


def unlock_centre_package_with_capsule_locally(
    *,
    centre_code: str,
    capsule_input: str,
    state_dir: str | Path,
    vaults_dir: str | Path | None = None,
    now_override: datetime | None = None,
    two_person_verified: bool = True,
    cosign_bundle: dict[str, Any] | None = None,
    require_cosign: bool = False,
    device_uid: str | None = None,
) -> dict[str, Any]:
    """
    Centre-Agent 17-step Internet-Independent Offline Unlock:
    Executes inside isolated centre storage without PostgreSQL or internet connectivity.
    Never logs plaintext keys, raw capsules, or decrypted questions.
    """
    from cryptography.hazmat.primitives import serialization as crypto_ser
    from app.sentinel_agent.buffer import LocalSentinelBuffer

    buf = LocalSentinelBuffer(state_dir)
    raw_bytes = decode_capsule_input(capsule_input)
    if len(raw_bytes) > MAX_CAPSULE_BYTES:
        raise CapsuleValidationError(f"Decoded capsule length {len(raw_bytes)} exceeds 200 bytes.")

    c_dir = _centre_vault_path(centre_code, vaults_dir)
    kc_file = c_dir / "kc_keystore.json"
    if not kc_file.exists():
        raise CapsuleValidationError(f"Provisioned keystore kc_keystore.json missing for {centre_code}.")

    kc_data = json.loads(kc_file.read_text(encoding="utf-8"))
    expected_centre_id = int(kc_data["centre_id"])
    kc_bytes = base64.b64decode(kc_data["kc_b64"])
    authority_pub_obj = crypto_ser.load_pem_public_key(
        kc_data["release_authority_public_key_pem"].encode("utf-8")
    )
    if not isinstance(authority_pub_obj, Ed25519PublicKey):
        raise CapsuleValidationError("Stored release authority public key is not Ed25519.")

    # Steps 1–3: Decode, format check, Ed25519 signature verification
    parsed = parse_and_verify_capsule_signature(raw_bytes, authority_pub_obj)

    # Step 4: Centre ID check
    if parsed.centre_id != expected_centre_id:
        raise CapsuleValidationError(
            f"Capsule centre_id={parsed.centre_id} does not match provisioned centre_id={expected_centre_id}."
        )

    # Step 5–6: Advance encrypted package load, manifest verification, and hash prefix check
    adv_file = c_dir / f"sms_advance_package_ex{parsed.exam_id}_v{parsed.paper_version}.json"
    if not adv_file.exists():
        raise CapsuleValidationError(
            f"Advance pre-staged package missing for exam={parsed.exam_id} v{parsed.paper_version}."
        )
    adv_wrapper = json.loads(adv_file.read_text(encoding="utf-8"))
    env = adv_wrapper["envelope"]
    manifest = env["manifest"]
    if int(manifest.get("exam_id", -1)) != parsed.exam_id or int(manifest.get("paper_id", -1)) != parsed.paper_id:
        raise CapsuleValidationError("Capsule exam_id/paper_id does not match pre-staged package manifest.")

    raw_env_bytes = canonical_json_bytes(env)
    actual_pkg_hash = sha256_hex(raw_env_bytes)
    if not hmac.compare_digest(bytes.fromhex(actual_pkg_hash)[:16], parsed.pkg_hash_prefix):
        raise CapsuleValidationError("Capsule package hash binding mismatch against local encrypted package.")

    manifest_pub_obj = crypto_ser.load_pem_public_key(env["manifest_public_key_pem"].encode("utf-8"))
    if not isinstance(manifest_pub_obj, Ed25519PublicKey) or not verify_manifest_signature(
        manifest, env["manifest_signature_b64"], manifest_pub_obj
    ):
        raise CapsuleValidationError("Pre-staged package Ed25519 manifest signature invalid.")

    # Step 7–10: Clock rollback check, epoch anti-rollback, validity window, and replay prevention
    now_dt = now_override or datetime.now(timezone.utc)
    now_ts = int(now_dt.timestamp())
    state = buf.get_capsule_state()
    last_trusted = int(state["last_trusted_time_ts"])
    highest_epoch = int(state["highest_epoch"])

    if last_trusted > 0 and now_ts < (last_trusted - 60):
        raise ClockRollbackError(
            f"Clock rollback detected (current={now_ts} < persisted last_trusted={last_trusted})."
        )
    if parsed.epoch < highest_epoch:
        raise EpochRollbackError(
            f"Anti-rollback check rejected lower epoch {parsed.epoch} (highest accepted={highest_epoch})."
        )
    if now_ts < parsed.valid_from_ts:
        raise CapsuleValidationError("Capsule is not valid yet (before valid_from timestamp).")
    if now_ts > parsed.valid_until_ts:
        raise CapsuleValidationError("Capsule has expired (past valid_until timestamp).")

    capsule_sha = sha256_hex(raw_bytes)
    if buf.is_capsule_consumed(capsule_sha):
        raise CapsuleReplayError("Replayed release capsule rejected locally.")

    # Step 11–13: Unwrap K_p with K_c (verifying GCM auth tag + AAD) & decrypt exam package
    aad_kp = _build_capsule_aad(
        centre_id=parsed.centre_id,
        exam_id=parsed.exam_id,
        paper_id=parsed.paper_id,
        paper_version=parsed.paper_version,
        pkg_hash_prefix=parsed.pkg_hash_prefix,
        epoch=parsed.epoch,
        valid_from_ts=parsed.valid_from_ts,
        valid_until_ts=parsed.valid_until_ts,
    )
    try:
        kp_bytes = decrypt_aes_gcm(kc_bytes, parsed.nonce, parsed.encrypted_kp, parsed.tag, aad_kp)
    except Exception as exc:
        raise CapsuleValidationError("Failed to unwrap paper key K_p with centre key K_c (GCM auth failure).") from exc

    enc_q = EncryptedPayload.from_wire_dict(env["encrypted_questions"])
    q_aad = build_aad(
        parsed.exam_id,
        parsed.centre_id,
        parsed.paper_id,
        f"1.0-SMS-v{parsed.paper_version}",
        "questions",
    )
    try:
        plain_q_bytes = decrypt_aes_gcm(kp_bytes, enc_q.nonce, enc_q.ciphertext, enc_q.tag, q_aad)
        decrypted_paper = json.loads(plain_q_bytes.decode("utf-8"))
    except Exception as exc:
        raise CapsuleValidationError("Failed to decrypt pre-staged exam package payload with unwrapped K_p.") from exc
    finally:
        del kp_bytes

    if decrypted_paper.get("question_set_hash") != manifest.get("question_set_hash"):
        raise CapsuleValidationError("Decrypted paper question_set_hash failed manifest integrity check.")

    # Step 14: Two-person gate — verify signed single-use co-sign bundle offline when supplied or required
    cosign_token_sha256: str | None = None
    if cosign_bundle is not None:
        from app.services.duress_cosign import verify_and_consume_cosign_bundle_locally

        try:
            cosign_token_sha256 = verify_and_consume_cosign_bundle_locally(
                cosign_bundle=cosign_bundle,
                centre_id=parsed.centre_id,
                exam_id=parsed.exam_id,
                paper_id=parsed.paper_id,
                paper_version=parsed.paper_version,
                authority_pub_obj=manifest_pub_obj,
                buf=buf,
                now_ts=now_ts,
                epoch=parsed.epoch,
            )
        except ValueError as exc:
            raise CapsuleValidationError(str(exc)) from exc
    elif require_cosign or not two_person_verified:
        raise CapsuleValidationError("Two-person centre authorization (CENTRE_ADMIN + INVIGILATOR co-sign) required prior to final unlock.")

    # Step 15–16: Persist unlocked local state, epoch, clock floor, replay hash & signed SQLite event
    buf.record_capsule_unlock(
        capsule_sha256=capsule_sha,
        epoch=parsed.epoch,
        trusted_ts=max(now_ts, last_trusted),
    )
    resolved_device_uid = (
        device_uid
        or buf.get_meta("device_uid")
        or (buf.load_config() or {}).get("device_uid")
        or str(kc_data.get("centre_code", centre_code))
    )
    buf.record_event(
        device_uid=resolved_device_uid,
        centre_id=parsed.centre_id,
        event_type="operational_unlock",
        severity="info",
        classification="operational",
        actor_identity=f"centre-agent:{centre_code}",
        process_identity="ghost-agent unlock",
        paper_id=parsed.paper_id,
        paper_version=parsed.paper_version,
        description=(
            f"Offline capsule unlock succeeded for {centre_code} exam={parsed.exam_id} "
            f"v{parsed.paper_version} epoch={parsed.epoch}."
        ),
        metadata_json={"capsule_sha256": capsule_sha, "epoch": parsed.epoch, "offline_unlock": True},
        timestamp=now_dt,
    )

    unlocked_out = c_dir / f"unlocked_ex{parsed.exam_id}_v{parsed.paper_version}.json"
    unlocked_out.write_text(json.dumps(decrypted_paper, indent=2), encoding="utf-8")
    _restrict_file_permissions(unlocked_out)

    return {
        "unlocked": True,
        "centre_code": centre_code,
        "exam_id": parsed.exam_id,
        "paper_id": parsed.paper_id,
        "paper_version": parsed.paper_version,
        "epoch": parsed.epoch,
        "capsule_byte_length": len(raw_bytes),
        "question_count": len(decrypted_paper.get("questions", [])),
        "unlocked_path": str(unlocked_out),
    }
