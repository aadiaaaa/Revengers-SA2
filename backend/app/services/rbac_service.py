"""Role-Based Access Control (RBAC), password hashing, TOTP MFA, session & audit service."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import struct
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import _restrict_file_permissions, settings
from app.models import (
    AuditLog,
    Centre,
    CentreDevice,
    Exam,
    ExaminationAssignment,
    ExamSession,
    Invigilator,
    Paper,
    PasswordResetToken,
    Permission,
    Role,
    RolePermission,
    Setter,
    Student,
    Trustee,
    User,
    UserPermission,
    UserSession,
)
from app.services.integrity import sha256_hex
from app.services.trustee_service import bootstrap_default_trustees, ensure_trustee_auth_tokens

ROLE_DEFINITIONS: list[tuple[str, str, str, str]] = [
    ("SUPER_ADMIN", "Super Administrator", "Full examination authority platform governance & configuration.", "/admin"),
    ("EXAM_TRUSTEE", "Examination Release Trustee", "Independent 3-of-5 release quorum custodian & integrity auditor.", "/trustee"),
    ("SETTER", "Question Setter", "Author and manage personal examination questions without peer/admin bank access.", "/setter"),
    ("CENTRE_ADMIN", "Centre Administrator", "Manage a single assigned centre's staff, candidates, server, and packages.", "/centre"),
    ("INVIGILATOR", "Room Invigilator", "Monitor assigned exam rooms, record attendance, and flag incidents.", "/invigilator"),
    ("STUDENT", "Examination Candidate", "Access assigned examination session, save responses, and submit.", "/student"),
    ("INVESTIGATOR", "Forensic Investigator", "Inspect assigned Ghost Forensics cases, verify evidence chains, and draft findings.", "/forensics"),
]

PERMISSION_DEFINITIONS: list[tuple[str, str, str, str, str]] = [
    ("platform.overview", "Platform Overview", "platform", "read", "View global dashboard & system metrics"),
    ("users.manage", "Manage Users", "users", "write", "Create, activate, suspend, and reset user accounts"),
    ("roles.manage", "Manage Roles & Permissions", "roles", "write", "Inspect and assign user permission overrides"),
    ("centres.manage", "Manage Centres", "centres", "write", "Create and manage examination centres"),
    ("setters.manage", "Manage Setters", "setters", "write", "Create and manage question setters"),
    ("trustees.manage", "Manage Trustees", "trustees", "write", "Provision and oversee release trustees"),
    ("exams.manage", "Manage Examinations", "exams", "write", "Configure examination policies and schedules"),
    ("factory.generate", "Generate Papers", "factory", "execute", "Run constraint-aware centre paper generation"),
    ("questions.read_all", "Read All Questions", "questions", "read", "Read entire question bank and answers"),
    ("questions.write_own", "Write Own Questions", "questions", "write", "Create and edit own submitted questions"),
    ("questions.read_own", "Read Own Questions", "questions", "read", "View own submitted questions and usage stats"),
    ("papers.read_all", "Read Generated Papers", "papers", "read", "Inspect all centre papers"),
    ("crypto.manage", "Manage Encrypted Packages", "crypto", "write", "Generate and verify encrypted exam packages"),
    ("registry.manage", "Manage Merkle Registry", "registry", "write", "Commit and audit Merkle assignment registry"),
    ("release.manage", "Manage Release Requests", "release", "write", "Create, authorize, pre-stage, and unlock releases"),
    ("trustee.requests.read", "Inspect Release Requests", "trustee", "read", "Inspect release requests, Merkle proofs & readiness"),
    ("trustee.requests.decide", "Approve / Reject Release", "trustee", "write", "Submit independent Ed25519 release decisions"),
    ("trustee.integrity.verify", "Verify Release Integrity", "trustee", "execute", "Execute cryptographic verification checks"),
    ("centre.self.manage", "Manage Assigned Centre", "centre", "write", "View and manage own centre schedule & offline sync"),
    ("centre.invigilators.manage", "Manage Centre Invigilators", "centre", "write", "Provision and manage invigilators in own centre"),
    ("centre.students.manage", "Manage Centre Students", "centre", "write", "Provision and assign students in own centre"),
    ("centre.devices.manage", "Manage Centre Devices", "centre", "write", "Register and monitor local servers and terminals"),
    ("centre.packages.verify", "Verify Centre Packages", "centre", "execute", "Inspect and verify encrypted packages for own centre"),
    ("centre.incidents.manage", "Manage Centre Incidents", "centre", "write", "Inspect and resolve incidents in own centre"),
    ("invigilator.sessions.read", "Read Assigned Sessions", "invigilator", "read", "View assigned rooms and candidates"),
    ("invigilator.attendance.write", "Update Candidate Attendance", "invigilator", "write", "Mark candidate attendance and room progress"),
    ("invigilator.incidents.write", "Report Room Incidents", "invigilator", "write", "Flag suspicious activity and file room incidents"),
    ("student.exam.read", "Read Assigned Exam", "student", "read", "View own exam instructions, timer, and sanitized questions"),
    ("student.exam.submit", "Save & Submit Exam", "student", "write", "Auto-save responses and submit examination"),
    ("student.results.read", "Read Own Published Results", "student", "read", "View own published examination results and performance breakdown"),
    ("results.manage", "Manage Results & Publication", "results", "write", "Evaluate candidate responses, inspect reports, and publish exam results"),
    ("sentinel.manage", "Manage Ghost Sentinel Security", "sentinel", "write", "Monitor all centres/devices, investigate security incidents, and manage escalations"),
    ("forensics.investigate", "Conduct Forensic Investigations", "forensics", "write", "Inspect assigned forensic cases, collect/verify evidence, annotate, draft findings and reports"),
    ("forensics.admin", "Govern Forensic Investigations", "forensics", "admin", "Create/assign forensic cases, review findings, finalize reports, and close cases"),
    ("centre.sentinel.read", "Read Centre Sentinel Status", "centre_sentinel", "read", "View own centre security events, agent health, and alerts"),
    ("invigilator.sentinel.alerts", "Read Exam-Critical Alerts", "invigilator_sentinel", "read", "View examination-critical security alerts scoped to assigned centre"),
    ("audit.read_global", "Read Global Audit Logs", "audit", "read", "View platform-wide audit trail"),
    ("audit.read_centre", "Read Centre Audit Logs", "audit", "read", "View centre-scoped audit trail"),
]

ROLE_DEFAULT_PERMISSIONS: dict[str, list[str]] = {
    "SUPER_ADMIN": [p[0] for p in PERMISSION_DEFINITIONS if not p[0].startswith(("trustee.requests.decide", "student."))],
    "EXAM_TRUSTEE": [
        "trustee.requests.read",
        "trustee.requests.decide",
        "trustee.integrity.verify",
        "audit.read_global",
    ],
    "SETTER": [
        "questions.read_own",
        "questions.write_own",
    ],
    "CENTRE_ADMIN": [
        "centre.self.manage",
        "centre.invigilators.manage",
        "centre.students.manage",
        "centre.devices.manage",
        "centre.packages.verify",
        "centre.incidents.manage",
        "centre.sentinel.read",
        "audit.read_centre",
    ],
    "INVIGILATOR": [
        "invigilator.sessions.read",
        "invigilator.attendance.write",
        "invigilator.incidents.write",
        "invigilator.sentinel.alerts",
    ],
    "STUDENT": [
        "student.exam.read",
        "student.exam.submit",
        "student.results.read",
    ],
    "INVESTIGATOR": [
        "forensics.investigate",
    ],
}

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.b64decode(parts[4])
        expected_dk = base64.b64decode(parts[5])
        actual_dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected_dk),
        )
        return hmac.compare_digest(actual_dk, expected_dk)
    except Exception:
        return False


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def compute_totp(secret_b32: str, *, for_time: int | None = None, step: int = 30) -> str:
    pad = "=" * ((8 - len(secret_b32) % 8) % 8)
    key = base64.b32decode(secret_b32.upper() + pad, casefold=True)
    counter = int((for_time if for_time is not None else int(time.time())) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code_int:06d}"


def verify_totp(secret_b32: str, code: str, *, window: int = 1) -> bool:
    cleaned = code.strip().replace(" ", "")
    if len(cleaned) != 6 or not cleaned.isdigit():
        return False
    now_s = int(time.time())
    for delta in range(-window, window + 1):
        expected = compute_totp(secret_b32, for_time=now_s + delta * 30)
        if hmac.compare_digest(cleaned.encode("ascii"), expected.encode("ascii")):
            return True
    return False


def build_totp_uri(username: str, secret_b32: str) -> str:
    return f"otpauth://totp/GhostPaper2:{username}?secret={secret_b32}&issuer=GhostPaper2"


def ensure_roles_and_permissions(db: Session) -> dict[str, Role]:
    existing_roles = {r.code: r for r in db.scalars(select(Role)).all()}
    changed = False
    for code, name, desc, prefix in ROLE_DEFINITIONS:
        if code not in existing_roles:
            role = Role(
                code=code,
                name=name,
                description=desc,
                portal_prefix=prefix,
                is_system=True,
            )
            db.add(role)
            db.flush()
            existing_roles[code] = role
            changed = True

    existing_perms = {p.code: p for p in db.scalars(select(Permission)).all()}
    for code, name, resource, action, desc in PERMISSION_DEFINITIONS:
        if code not in existing_perms:
            perm = Permission(
                code=code,
                name=name,
                resource=resource,
                action=action,
                description=desc,
            )
            db.add(perm)
            db.flush()
            existing_perms[code] = perm
            changed = True

    existing_links = {
        (rp.role_id, rp.permission_id)
        for rp in db.scalars(select(RolePermission)).all()
    }
    for role_code, perm_codes in ROLE_DEFAULT_PERMISSIONS.items():
        role = existing_roles[role_code]
        for p_code in perm_codes:
            perm = existing_perms[p_code]
            if (role.id, perm.id) not in existing_links:
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))
                existing_links.add((role.id, perm.id))
                changed = True

    if changed:
        db.commit()
    return existing_roles


def get_effective_permissions(db: Session, user: User) -> set[str]:
    """Default-deny permission resolution: role grants + user allows - user denies."""
    if user.status != "active" or not user.is_active:
        return set()

    role_perms = set(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == user.role_id)
        ).all()
    )
    overrides = db.execute(
        select(Permission.code, UserPermission.effect)
        .join(UserPermission, UserPermission.permission_id == Permission.id)
        .where(UserPermission.user_id == user.id)
    ).all()
    for p_code, effect in overrides:
        if effect == "allow":
            role_perms.add(p_code)
        elif effect == "deny":
            role_perms.discard(p_code)
    return role_perms


def record_audit_log(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | int | None = None,
    actor_user: User | None = None,
    actor_username: str | None = None,
    actor_role: str | None = None,
    centre_id: int | None = None,
    outcome: str = "success",
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    row = AuditLog(
        actor_user_id=actor_user.id if actor_user else None,
        actor_username=actor_user.username if actor_user else (actor_username or "anonymous"),
        actor_role=actor_user.role_code if actor_user else (actor_role or "ANONYMOUS"),
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        centre_id=centre_id if centre_id is not None else (actor_user.centre_id if actor_user else None),
        outcome=outcome,
        ip_address=ip_address,
        details=details or {},
    )
    db.add(row)
    if commit:
        db.commit()
        db.refresh(row)
    return row


def create_user_session(
    db: Session,
    user: User,
    *,
    mfa_verified: bool = False,
    ip_address: str | None = None,
    user_agent: str | None = None,
    ttl_hours: int = 12,
) -> tuple[str, UserSession]:
    raw_token = f"gpsess_{secrets.token_urlsafe(36)}"
    token_hash = sha256_hex(raw_token.encode("utf-8"))
    now = datetime.now(timezone.utc)
    sess = UserSession(
        session_id_hex=secrets.token_hex(16),
        user_id=user.id,
        role_code=user.role_code,
        token_hash=token_hash,
        ip_address=ip_address,
        user_agent=(user_agent[:250] if user_agent else None),
        mfa_verified=mfa_verified,
        is_revoked=False,
        expires_at=now + timedelta(hours=ttl_hours),
        last_seen_at=now,
    )
    user.last_login_at = now
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return raw_token, sess


def resolve_session_user(db: Session, raw_token: str) -> tuple[User, UserSession] | None:
    if not raw_token:
        return None
    tok_hash = sha256_hex(raw_token.encode("utf-8"))
    row = db.execute(
        select(UserSession, User)
        .join(User, UserSession.user_id == User.id)
        .where(UserSession.token_hash == tok_hash)
    ).first()
    if row is None:
        return None
    sess, user = row
    now = datetime.now(timezone.utc)
    if sess.is_revoked or sess.expires_at <= now:
        return None
    if user.status != "active" or not user.is_active:
        return None
    sess.last_seen_at = now
    db.commit()
    return user, sess


def revoke_session_by_token(db: Session, raw_token: str) -> bool:
    tok_hash = sha256_hex(raw_token.encode("utf-8"))
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == tok_hash))
    if sess is None:
        return False
    sess.is_revoked = True
    db.commit()
    return True


def revoke_all_user_sessions(db: Session, user_id: int) -> int:
    sessions = list(
        db.scalars(
            select(UserSession).where(UserSession.user_id == user_id, UserSession.is_revoked.is_(False))
        ).all()
    )
    for s in sessions:
        s.is_revoked = True
    return len(sessions)


def request_password_reset(
    db: Session,
    user: User,
    *,
    requested_by: User | None = None,
    ttl_minutes: int = 30,
) -> tuple[str, PasswordResetToken]:
    raw_token = f"gprst_{secrets.token_urlsafe(30)}"
    token_hash = sha256_hex(raw_token.encode("utf-8"))
    rec = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes),
        requested_by_user_id=requested_by.id if requested_by else None,
    )
    db.add(rec)
    record_audit_log(
        db,
        action="password_reset_requested",
        resource_type="user",
        resource_id=user.id,
        actor_user=requested_by or user,
        details={"target_username": user.username},
    )
    db.commit()
    db.refresh(rec)
    return raw_token, rec


def confirm_password_reset(db: Session, raw_token: str, new_password: str) -> User:
    tok_hash = sha256_hex(raw_token.encode("utf-8"))
    rec = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == tok_hash))
    now = datetime.now(timezone.utc)
    if rec is None or rec.used_at is not None or rec.expires_at <= now:
        raise ValueError("Password reset token is invalid, expired, or already used.")
    user = db.get(User, rec.user_id)
    if user is None or user.status != "active" or not user.is_active:
        raise ValueError("Target account is unavailable or suspended.")

    user.password_hash = hash_password(new_password)
    user.must_reset_password = False
    rec.used_at = now
    revoked_count = revoke_all_user_sessions(db, user.id)
    record_audit_log(
        db,
        action="password_reset_completed",
        resource_type="user",
        resource_id=user.id,
        actor_user=user,
        details={"revoked_sessions": revoked_count},
    )
    db.commit()
    db.refresh(user)
    return user


def _ensure_user_row(
    db: Session,
    *,
    username: str,
    email: str,
    full_name: str,
    password: str,
    role: Role,
    centre_id: int | None = None,
    setter_id: int | None = None,
    trustee_id: int | None = None,
) -> tuple[User, bool]:
    existing = db.scalar(select(User).where(User.username == username))
    if existing is not None:
        changed = False
        if centre_id is not None and existing.centre_id is None:
            existing.centre_id = centre_id
            changed = True
        if setter_id is not None and existing.setter_id is None:
            existing.setter_id = setter_id
            changed = True
        if trustee_id is not None and existing.trustee_id is None:
            existing.trustee_id = trustee_id
            changed = True
        if changed:
            db.flush()
        return existing, False

    u = User(
        username=username,
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        role_id=role.id,
        role_code=role.code,
        status="active",
        is_active=True,
        mfa_enabled=False,
        centre_id=centre_id,
        setter_id=setter_id,
        trustee_id=trustee_id,
    )
    db.add(u)
    db.flush()
    return u, True


def _resolve_dev_demo_password(role_code: str) -> str:
    """
    Resolve a local development-only password without hardcoding production secrets.
    Stored cleanly in ignored backend/secrets/dev_portal_accounts.txt.
    """
    env_override = os.environ.get("GHOST_PAPER_DEV_DEMO_PASSWORD")
    if env_override and len(env_override.strip()) >= 8:
        return env_override.strip()
    dev_defaults = {
        "SUPER_ADMIN": "GhostAdmin!2026",
        "EXAM_TRUSTEE": "GhostTrustee!2026",
        "SETTER": "GhostSetter!2026",
        "CENTRE_ADMIN": "GhostCentre!2026",
        "INVIGILATOR": "GhostInvig!2026",
        "STUDENT": "GhostStudent!2026",
        "INVESTIGATOR": "GhostForensics!2026",
    }
    return dev_defaults[role_code]


def seed_dev_rbac_accounts(db: Session) -> dict[str, Any] | None:
    """
    Development-only idempotent seeder creating accounts across all 6 roles:
    1 Super Admin, 5 Trustees, 2 Setters, 2 Centre Admins, 2 Invigilators, 4 Students.
    Disabled in production mode (`GHOST_PAPER_ENV=production`).
    """
    roles = ensure_roles_and_permissions(db)
    if settings.is_production:
        return None

    created_accounts: list[tuple[str, str, str, str, str]] = []

    # 1. 1 Super Admin
    admin_pw = _resolve_dev_demo_password("SUPER_ADMIN")
    _, _ = _ensure_user_row(
        db,
        username="superadmin",
        email="superadmin@ghostpaper.exam",
        full_name="Chief Examination Authority Admin",
        password=admin_pw,
        role=roles["SUPER_ADMIN"],
    )
    created_accounts.append(("SUPER_ADMIN", "superadmin", "superadmin@ghostpaper.exam", admin_pw, "Global Authority"))

    # 2. 5 Trustees (linked to TR-01 .. TR-05)
    trustees = bootstrap_default_trustees(db)
    ensure_trustee_auth_tokens(db)
    tr_pw = _resolve_dev_demo_password("EXAM_TRUSTEE")
    for idx, t in enumerate(trustees, start=1):
        uname = f"trustee{idx}"
        _ensure_user_row(
            db,
            username=uname,
            email=t.email,
            full_name=f"{t.name} ({t.role})",
            password=tr_pw,
            role=roles["EXAM_TRUSTEE"],
            trustee_id=t.id,
        )
        created_accounts.append(("EXAM_TRUSTEE", uname, t.email, tr_pw, f"Trustee {t.code}"))

    # 3. 2 Setters (linked to first 2 setters if seeded, else create 2 setters)
    setters = list(db.scalars(select(Setter).order_by(Setter.id.asc()).limit(2)).all())
    if not setters:
        for idx, (sc, sn, se, sd) in enumerate(
            [
                ("SET-001", "Dr. Aarav Sharma", "setter.001@ghostpaper.exam", "Algorithms & Systems"),
                ("SET-002", "Dr. Bhavna Patel", "setter.002@ghostpaper.exam", "Operating Systems"),
            ],
            start=1,
        ):
            s_obj = Setter(code=sc, name=sn, email=se, department=sd, is_active=True)
            db.add(s_obj)
            db.flush()
            setters.append(s_obj)

    setter_pw = _resolve_dev_demo_password("SETTER")
    for idx, s_obj in enumerate(setters, start=1):
        uname = f"setter{idx}"
        _ensure_user_row(
            db,
            username=uname,
            email=s_obj.email,
            full_name=f"{s_obj.name} ({s_obj.department})",
            password=setter_pw,
            role=roles["SETTER"],
            setter_id=s_obj.id,
        )
        created_accounts.append(("SETTER", uname, s_obj.email, setter_pw, f"Setter {s_obj.code}"))

    # 4. 2 Centre Administrators belonging to 2 distinct centres (online CTR-001 & offline CTR-401 if available)
    c1 = db.scalar(select(Centre).where(Centre.connectivity_mode == "online").order_by(Centre.code.asc()).limit(1))
    c2 = db.scalar(select(Centre).where(Centre.connectivity_mode == "offline").order_by(Centre.code.asc()).limit(1))
    if c1 is None:
        c1 = Centre(
            code="CTR-001",
            name="Delhi North Examination Centre 001",
            city="New Delhi",
            region="North",
            capacity=300,
            connectivity_mode="online",
        )
        db.add(c1)
        db.flush()
    if c2 is None or c2.id == c1.id:
        c2 = db.scalar(select(Centre).where(Centre.id != c1.id).order_by(Centre.code.asc()).limit(1))
    if c2 is None:
        c2 = Centre(
            code="CTR-401",
            name="Leh Offline Mountain Centre 401",
            city="Leh",
            region="North",
            capacity=150,
            connectivity_mode="offline",
        )
        db.add(c2)
        db.flush()

    centres_for_demo = [c1, c2]
    ca_pw = _resolve_dev_demo_password("CENTRE_ADMIN")
    for idx, ctr in enumerate(centres_for_demo, start=1):
        uname = f"centre{idx}"
        email = f"centre{idx}@ghostpaper.exam"
        _ensure_user_row(
            db,
            username=uname,
            email=email,
            full_name=f"Centre Admin — {ctr.name}",
            password=ca_pw,
            role=roles["CENTRE_ADMIN"],
            centre_id=ctr.id,
        )
        created_accounts.append(("CENTRE_ADMIN", uname, email, ca_pw, f"{ctr.code} ({ctr.connectivity_mode})"))

        # Ensure at least one registered local server device for each demo centre
        dev_code = f"SRV-{ctr.code}"
        if db.scalar(select(CentreDevice).where(CentreDevice.device_code == dev_code)) is None:
            db.add(
                CentreDevice(
                    centre_id=ctr.id,
                    device_code=dev_code,
                    device_type="local_server",
                    hostname=f"srv-{ctr.code.lower()}.local",
                    ip_address=f"10.10.{idx}.10",
                    status="online" if ctr.connectivity_mode == "online" else "offline",
                )
            )

    # 5. 2 Invigilators (one per centre) + ExamSessions
    active_exam = db.scalar(select(Exam).order_by(Exam.id.asc()).limit(1))
    inv_pw = _resolve_dev_demo_password("INVIGILATOR")
    demo_sessions: list[ExamSession] = []
    for idx, ctr in enumerate(centres_for_demo, start=1):
        uname = f"invig{idx}"
        email = f"invig{idx}@ghostpaper.exam"
        inv_user, _ = _ensure_user_row(
            db,
            username=uname,
            email=email,
            full_name=f"Invigilator {idx} — {ctr.code}",
            password=inv_pw,
            role=roles["INVIGILATOR"],
            centre_id=ctr.id,
        )
        inv = db.scalar(select(Invigilator).where(Invigilator.user_id == inv_user.id))
        if inv is None:
            inv = Invigilator(
                code=f"INV-{ctr.code}-01",
                user_id=inv_user.id,
                centre_id=ctr.id,
                full_name=inv_user.full_name,
                email=email,
                phone=f"+91-900000010{idx}",
                assigned_room=f"HALL-{idx}A",
                is_active=True,
            )
            db.add(inv)
            db.flush()
        created_accounts.append(("INVIGILATOR", uname, email, inv_pw, f"{ctr.code} / {inv.assigned_room}"))

        # Link an active ExamSession to this centre's paper if an exam exists
        if active_exam is not None:
            sess_code = f"SESS-{ctr.code}-01"
            ex_sess = db.scalar(select(ExamSession).where(ExamSession.session_code == sess_code))
            paper = db.scalar(
                select(Paper)
                .where(Paper.exam_id == active_exam.id, Paper.centre_id == ctr.id)
                .order_by(Paper.id.desc())
                .limit(1)
            )
            if ex_sess is None:
                now = datetime.now(timezone.utc)
                ex_sess = ExamSession(
                    session_code=sess_code,
                    exam_id=active_exam.id,
                    centre_id=ctr.id,
                    paper_id=paper.id if paper else None,
                    invigilator_id=inv.id,
                    title=f"{active_exam.title} — {ctr.code}",
                    room_code=inv.assigned_room,
                    scheduled_start=now - timedelta(minutes=15),
                    scheduled_end=now + timedelta(minutes=165),
                    duration_minutes=120,
                    status="live",
                )
                db.add(ex_sess)
                db.flush()
            elif ex_sess.paper_id is None and paper is not None:
                ex_sess.paper_id = paper.id
            demo_sessions.append(ex_sess)

    # 6. 4 Students belonging to the 2 different centres (2 per centre)
    stu_pw = _resolve_dev_demo_password("STUDENT")
    student_specs = [
        ("student1", "CAND-001-01", "20260001", "Aarav Mehta", centres_for_demo[0], 0),
        ("student2", "CAND-001-02", "20260002", "Diya Krishnan", centres_for_demo[0], 0),
        ("student3", "CAND-401-01", "20264001", "Stanzin Dorje", centres_for_demo[1], 1),
        ("student4", "CAND-401-02", "20264002", "Ananya Sengupta", centres_for_demo[1], 1),
    ]
    for s_idx, (uname, c_code, roll, full_name, ctr, sess_idx) in enumerate(student_specs, start=1):
        email = f"{uname}@ghostpaper.exam"
        st_user, _ = _ensure_user_row(
            db,
            username=uname,
            email=email,
            full_name=full_name,
            password=stu_pw,
            role=roles["STUDENT"],
            centre_id=ctr.id,
        )
        stu = db.scalar(select(Student).where(Student.user_id == st_user.id))
        if stu is None:
            stu = Student(
                candidate_code=c_code,
                roll_number=roll,
                user_id=st_user.id,
                centre_id=ctr.id,
                full_name=full_name,
                email=email,
                is_active=True,
            )
            db.add(stu)
            db.flush()
        created_accounts.append(("STUDENT", uname, email, stu_pw, f"{ctr.code} ({c_code})"))

        if demo_sessions and sess_idx < len(demo_sessions):
            sess = demo_sessions[sess_idx]
            existing_assign = db.scalar(
                select(ExaminationAssignment).where(
                    ExaminationAssignment.session_id == sess.id,
                    ExaminationAssignment.student_id == stu.id,
                )
            )
            if existing_assign is None:
                db.add(
                    ExaminationAssignment(
                        exam_id=sess.exam_id,
                        session_id=sess.id,
                        centre_id=ctr.id,
                        student_id=stu.id,
                        paper_id=sess.paper_id,
                        seat_number=f"S-{s_idx:03d}",
                        attendance_status="present",
                        submission_status="not_started",
                        responses_json={},
                    )
                )

    # 7. Dedicated Forensic Investigator account (Phase 4 GHOST FORENSICS)
    invst_pw = _resolve_dev_demo_password("INVESTIGATOR")
    _ensure_user_row(
        db,
        username="investigator1",
        email="investigator1@ghostpaper.exam",
        full_name="Lead Digital Forensics Investigator",
        password=invst_pw,
        role=roles["INVESTIGATOR"],
    )
    created_accounts.append(("INVESTIGATOR", "investigator1", "investigator1@ghostpaper.exam", invst_pw, "Assigned Forensic Cases"))

    db.commit()

    # Persist ignored dev-only credentials inventory under backend/secrets/dev_portal_accounts.txt
    secrets_dir = Path(settings.trustee_secrets_dir).resolve()
    secrets_dir.mkdir(parents=True, exist_ok=True)
    _restrict_file_permissions(secrets_dir)
    acct_file = secrets_dir / "dev_portal_accounts.txt"
    lines = [
        "# GHOST PAPER 2.0 — DEVELOPMENT PORTAL DEMO CREDENTIALS",
        "# WARNING: Local development ONLY. Ignored by Git and disabled in production.",
        "",
    ]
    for role_code, uname, email, pw, scope in created_accounts:
        lines.append(f"[{role_code}] username={uname} | email={email} | password={pw} | scope={scope}")
    acct_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _restrict_file_permissions(acct_file)

    return {"accounts_seeded": len(created_accounts), "file": str(acct_file)}
