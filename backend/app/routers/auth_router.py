from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_authenticated_context
from app.config import settings
from app.database import get_db
from app.models import AuditLog, Centre, Role, Setter, Trustee, User
from app.services.rbac_service import (
    build_totp_uri,
    compute_totp,
    confirm_password_reset,
    ensure_roles_and_permissions,
    generate_totp_secret,
    get_effective_permissions,
    hash_password,
    record_audit_log,
    request_password_reset,
    revoke_all_user_sessions,
    revoke_session_by_token,
    create_user_session,
    verify_password,
    verify_totp,
)

router = APIRouter(prefix="/api/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=2, max_length=180)
    password: str = Field(min_length=1, max_length=200)
    totp_code: str | None = Field(default=None, max_length=12)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class PasswordResetRequestIn(BaseModel):
    identifier: str = Field(min_length=2, max_length=180)


class PasswordResetConfirmIn(BaseModel):
    reset_token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class MfaCodeIn(BaseModel):
    totp_code: str = Field(min_length=6, max_length=12)


def _serialize_user_profile(db: Session, user: User) -> dict[str, Any]:
    role = db.get(Role, user.role_id)
    centre = db.get(Centre, user.centre_id) if user.centre_id else None
    setter = db.get(Setter, user.setter_id) if user.setter_id else None
    trustee = db.get(Trustee, user.trustee_id) if user.trustee_id else None
    perms = sorted(get_effective_permissions(db, user))
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "role_code": user.role_code,
        "role_name": role.name if role else user.role_code,
        "portal_prefix": role.portal_prefix if role else "/login",
        "status": user.status,
        "is_active": user.is_active,
        "mfa_enabled": user.mfa_enabled,
        "must_reset_password": user.must_reset_password,
        "centre_id": user.centre_id,
        "centre_code": centre.code if centre else None,
        "centre_name": centre.name if centre else None,
        "setter_id": user.setter_id,
        "setter_code": setter.code if setter else None,
        "trustee_id": user.trustee_id,
        "trustee_code": trustee.code if trustee else None,
        "permissions": perms,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat(),
    }


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ensure_roles_and_permissions(db)
    ident = payload.identifier.strip().lower()
    user = db.scalar(
        select(User).where(or_(User.username == ident, User.email == ident))
    )
    ip = request.client.host if request.client else None

    if user is None or not verify_password(payload.password, user.password_hash):
        record_audit_log(
            db,
            action="user_login_failed",
            resource_type="auth",
            actor_user=user,
            actor_username=ident,
            actor_role=user.role_code if user else "UNKNOWN",
            outcome="denied",
            ip_address=ip,
            details={"reason": "invalid_credentials"},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
        )

    if user.status != "active" or not user.is_active:
        record_audit_log(
            db,
            action="user_login_suspended",
            resource_type="auth",
            actor_user=user,
            outcome="denied",
            ip_address=ip,
            details={"reason": "account_suspended"},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or deactivated. Contact system administration.",
        )

    mfa_verified = False
    if user.mfa_enabled and user.mfa_secret_b32:
        if not payload.totp_code:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="MFA_REQUIRED: Enter the 6-digit authenticator TOTP code.",
            )
        if not verify_totp(user.mfa_secret_b32, payload.totp_code):
            record_audit_log(
                db,
                action="user_login_mfa_failed",
                resource_type="auth",
                actor_user=user,
                outcome="denied",
                ip_address=ip,
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid 6-digit MFA verification code.",
            )
        mfa_verified = True

    raw_token, sess = create_user_session(
        db,
        user,
        mfa_verified=mfa_verified,
        ip_address=ip,
        user_agent=request.headers.get("user-agent"),
    )
    record_audit_log(
        db,
        action="user_login_succeeded",
        resource_type="user_session",
        resource_id=sess.session_id_hex,
        actor_user=user,
        outcome="success",
        ip_address=ip,
        details={"mfa_verified": mfa_verified},
        commit=True,
    )
    profile = _serialize_user_profile(db, user)
    return {
        "access_token": raw_token,
        "token_type": "Bearer",
        "expires_at": sess.expires_at.isoformat(),
        "portal_prefix": profile["portal_prefix"],
        "role_code": user.role_code,
        "user": profile,
    }


@router.post("/logout")
def logout(
    request: Request,
    ctx: AuthContext = Depends(require_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    revoked = revoke_session_by_token(db, ctx.raw_token) if ctx.raw_token else False
    record_audit_log(
        db,
        action="user_logout",
        resource_type="user_session",
        resource_id=ctx.session.session_id_hex if ctx.session else None,
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        outcome="success",
        ip_address=request.client.host if request.client else None,
        commit=True,
    )
    return {"logged_out": True, "session_revoked": revoked}


@router.get("/me")
def get_me(
    ctx: AuthContext = Depends(require_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.user is None:
        return {
            "id": 0,
            "username": "custodian",
            "email": "custodian@ghostpaper.exam",
            "full_name": "Custodian Token Operator",
            "role_code": ctx.role_code,
            "role_name": ctx.role_code,
            "portal_prefix": "/trustee" if ctx.role_code == "EXAM_TRUSTEE" else "/admin",
            "status": "active",
            "is_active": True,
            "mfa_enabled": False,
            "must_reset_password": False,
            "centre_id": None,
            "setter_id": None,
            "trustee_id": ctx.trustee.id if ctx.trustee else None,
            "trustee_code": ctx.trustee.code if ctx.trustee else None,
            "permissions": sorted(ctx.permissions),
            "activity": [],
        }

    recent_logs = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.actor_user_id == ctx.user.id)
            .order_by(AuditLog.id.desc())
            .limit(12)
        ).all()
    )
    data = _serialize_user_profile(db, ctx.user)
    data["activity"] = [
        {
            "id": lg.id,
            "action": lg.action,
            "resource_type": lg.resource_type,
            "outcome": lg.outcome,
            "created_at": lg.created_at.isoformat(),
        }
        for lg in recent_logs
    ]
    return data


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    ctx: AuthContext = Depends(require_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.user is None:
        raise HTTPException(status_code=400, detail="Token-based custodian operators do not use passwords.")
    if not verify_password(payload.current_password, ctx.user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    try:
        ctx.user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    ctx.user.must_reset_password = False
    revoked_others = revoke_all_user_sessions(db, ctx.user.id)
    # Keep current session active if called via session
    if ctx.session is not None:
        ctx.session.is_revoked = False
    record_audit_log(
        db,
        action="user_password_changed",
        resource_type="user",
        resource_id=ctx.user.id,
        actor_user=ctx.user,
        outcome="success",
        commit=False,
    )
    db.commit()
    return {"password_updated": True, "revoked_other_sessions": max(0, revoked_others - 1)}


@router.post("/reset-password/request")
def request_reset(
    payload: PasswordResetRequestIn,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ident = payload.identifier.strip().lower()
    user = db.scalar(select(User).where(or_(User.username == ident, User.email == ident)))
    if user is None or user.status != "active":
        # Avoid account enumeration while keeping explicit structure
        return {
            "accepted": True,
            "message": "If an active account matches that identifier, a reset token has been generated.",
            "dev_reset_token": None,
        }
    raw_tok, rec = request_password_reset(db, user)
    return {
        "accepted": True,
        "message": "Password reset token issued.",
        "expires_at": rec.expires_at.isoformat(),
        "dev_reset_token": None if settings.is_production else raw_tok,
    }


@router.post("/reset-password/confirm")
def confirm_reset(
    payload: PasswordResetConfirmIn,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        user = confirm_password_reset(db, payload.reset_token, payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"reset_completed": True, "username": user.username}


@router.post("/mfa/setup")
def setup_mfa(
    ctx: AuthContext = Depends(require_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.user is None:
        raise HTTPException(status_code=400, detail="MFA enrollment applies to user accounts.")
    secret_b32 = generate_totp_secret()
    ctx.user.mfa_secret_b32 = secret_b32
    ctx.user.mfa_enabled = False
    db.commit()
    return {
        "secret_b32": secret_b32,
        "provisioning_uri": build_totp_uri(ctx.user.username, secret_b32),
        "dev_sample_code": None if settings.is_production else compute_totp(secret_b32),
    }


@router.post("/mfa/enable")
def enable_mfa(
    payload: MfaCodeIn,
    ctx: AuthContext = Depends(require_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.user is None or not ctx.user.mfa_secret_b32:
        raise HTTPException(status_code=400, detail="Run MFA setup before enabling.")
    if not verify_totp(ctx.user.mfa_secret_b32, payload.totp_code):
        raise HTTPException(status_code=422, detail="Invalid 6-digit TOTP verification code.")
    ctx.user.mfa_enabled = True
    record_audit_log(
        db,
        action="user_mfa_enabled",
        resource_type="user",
        resource_id=ctx.user.id,
        actor_user=ctx.user,
        outcome="success",
    )
    db.commit()
    return {"mfa_enabled": True}


@router.post("/mfa/disable")
def disable_mfa(
    ctx: AuthContext = Depends(require_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.user is None:
        raise HTTPException(status_code=400, detail="User session required.")
    ctx.user.mfa_enabled = False
    ctx.user.mfa_secret_b32 = None
    record_audit_log(
        db,
        action="user_mfa_disabled",
        resource_type="user",
        resource_id=ctx.user.id,
        actor_user=ctx.user,
        outcome="success",
    )
    db.commit()
    return {"mfa_enabled": False}
