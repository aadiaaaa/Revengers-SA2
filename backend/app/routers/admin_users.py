from __future__ import annotations

from datetime import datetime, timezone
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_super_admin_ctx
from app.config import settings
from app.database import get_db
from app.models import (
    AuditLog,
    Centre,
    Incident,
    Permission,
    Role,
    RolePermission,
    Setter,
    Trustee,
    User,
    UserPermission,
    UserSession,
)
from app.services.rbac_service import (
    ensure_roles_and_permissions,
    get_effective_permissions,
    hash_password,
    record_audit_log,
    request_password_reset,
    revoke_all_user_sessions,
)
from app.services.trustee_credentials import update_trustee_credential_status

router = APIRouter(prefix="/api/admin", tags=["super-admin-governance"])


class AdminCreateUserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    email: str = Field(min_length=5, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=140)
    password: str = Field(min_length=8, max_length=200)
    role_code: Literal["SUPER_ADMIN", "EXAM_TRUSTEE", "SETTER", "CENTRE_ADMIN", "INVESTIGATOR"]
    centre_id: int | None = None
    setter_id: int | None = None
    trustee_id: int | None = None
    department: str = Field(default="General Studies", max_length=120)
    mfa_enabled: bool = False


class AdminPermissionOverrideIn(BaseModel):
    permission_code: str = Field(min_length=3, max_length=80)
    effect: Literal["allow", "deny", "inherit"]


class CentreUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    city: str | None = Field(default=None, min_length=2, max_length=100)
    region: str | None = Field(default=None, min_length=2, max_length=80)
    capacity: int | None = Field(default=None, ge=1)
    connectivity_mode: Literal["online", "offline"] | None = None
    is_active: bool | None = None


def _user_out(db: Session, u: User) -> dict[str, Any]:
    centre = db.get(Centre, u.centre_id) if u.centre_id else None
    setter = db.get(Setter, u.setter_id) if u.setter_id else None
    trustee = db.get(Trustee, u.trustee_id) if u.trustee_id else None
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "full_name": u.full_name,
        "role_code": u.role_code,
        "status": u.status,
        "is_active": u.is_active,
        "mfa_enabled": u.mfa_enabled,
        "must_reset_password": u.must_reset_password,
        "centre_id": u.centre_id,
        "centre_code": centre.code if centre else None,
        "setter_id": u.setter_id,
        "setter_code": setter.code if setter else None,
        "trustee_id": u.trustee_id,
        "trustee_code": trustee.code if trustee else None,
        "permissions": sorted(get_effective_permissions(db, u)),
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "created_at": u.created_at.isoformat(),
    }


@router.get("/users")
def list_users(
    role_code: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    _ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(User).order_by(User.id.asc())
    if role_code:
        stmt = stmt.where(User.role_code == role_code)
    if status_filter:
        stmt = stmt.where(User.status == status_filter)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(User.username.ilike(term), User.email.ilike(term), User.full_name.ilike(term))
        )
    users = list(db.scalars(stmt).all())
    return [_user_out(db, u) for u in users]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: AdminCreateUserIn,
    ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    roles = ensure_roles_and_permissions(db)
    role = roles[payload.role_code]

    setter_id = payload.setter_id
    centre_id = payload.centre_id
    trustee_id = payload.trustee_id

    if payload.role_code == "CENTRE_ADMIN":
        if centre_id is None or db.get(Centre, centre_id) is None:
            raise HTTPException(status_code=422, detail="Valid centre_id is required for CENTRE_ADMIN.")

    if payload.role_code == "SETTER" and setter_id is None:
        setter_code = f"SET-{secrets.token_hex(3).upper()}"
        new_setter = Setter(
            code=setter_code,
            name=payload.full_name,
            email=str(payload.email),
            department=payload.department,
            is_active=True,
        )
        db.add(new_setter)
        db.flush()
        setter_id = new_setter.id
    elif setter_id is not None and db.get(Setter, setter_id) is None:
        raise HTTPException(status_code=404, detail="Setter not found.")

    if payload.role_code == "EXAM_TRUSTEE":
        if trustee_id is None or db.get(Trustee, trustee_id) is None:
            raise HTTPException(
                status_code=422,
                detail="Valid trustee_id (registered via trustee provisioning) is required for EXAM_TRUSTEE.",
            )

    user = User(
        username=payload.username.strip().lower(),
        email=str(payload.email).strip().lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role_id=role.id,
        role_code=role.code,
        status="active",
        is_active=True,
        mfa_enabled=payload.mfa_enabled,
        centre_id=centre_id,
        setter_id=setter_id,
        trustee_id=trustee_id,
        created_by_user_id=ctx.user.id if ctx.user else None,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username or email already exists.") from exc

    record_audit_log(
        db,
        action="admin_user_created",
        resource_type="user",
        resource_id=user.id,
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        outcome="success",
        details={"username": user.username, "role_code": user.role_code},
    )
    db.commit()
    db.refresh(user)
    return _user_out(db, user)


@router.post("/users/{user_id}/suspend")
def suspend_user(
    user_id: int,
    ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if ctx.user and ctx.user.id == user.id:
        raise HTTPException(status_code=422, detail="Cannot suspend your own active Super Admin session.")
    user.status = "suspended"
    user.is_active = False
    revoked = revoke_all_user_sessions(db, user.id)
    if user.trustee_id:
        tr = db.get(Trustee, user.trustee_id)
        if tr:
            update_trustee_credential_status(tr.code, "Revoked")
    record_audit_log(
        db,
        action="admin_user_suspended",
        resource_type="user",
        resource_id=user.id,
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        outcome="success",
        details={"username": user.username, "revoked_sessions": revoked},
    )
    db.commit()
    db.refresh(user)
    return _user_out(db, user)


@router.post("/users/{user_id}/activate")
def activate_user(
    user_id: int,
    ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.status = "active"
    user.is_active = True
    if user.trustee_id:
        tr = db.get(Trustee, user.trustee_id)
        if tr and tr.status == "active":
            update_trustee_credential_status(tr.code, "Active")
    record_audit_log(
        db,
        action="admin_user_activated",
        resource_type="user",
        resource_id=user.id,
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        outcome="success",
        details={"username": user.username},
    )
    db.commit()
    db.refresh(user)
    return _user_out(db, user)


@router.post("/users/{user_id}/reset-password")
def admin_issue_password_reset(
    user_id: int,
    ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.must_reset_password = True
    revoke_all_user_sessions(db, user.id)
    raw_tok, rec = request_password_reset(db, user, requested_by=ctx.user)
    return {
        "user_id": user.id,
        "username": user.username,
        "expires_at": rec.expires_at.isoformat(),
        "dev_reset_token": None if settings.is_production else raw_tok,
    }


@router.patch("/users/{user_id}/permissions")
def update_user_permission_override(
    user_id: int,
    payload: AdminPermissionOverrideIn,
    ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    perm = db.scalar(select(Permission).where(Permission.code == payload.permission_code))
    if perm is None:
        raise HTTPException(status_code=404, detail="Permission code not found.")

    existing = db.scalar(
        select(UserPermission).where(
            UserPermission.user_id == user.id, UserPermission.permission_id == perm.id
        )
    )
    if payload.effect == "inherit":
        if existing is not None:
            db.delete(existing)
    elif existing is None:
        db.add(
            UserPermission(
                user_id=user.id,
                permission_id=perm.id,
                effect=payload.effect,
                granted_by_user_id=ctx.user.id if ctx.user else None,
            )
        )
    else:
        existing.effect = payload.effect

    record_audit_log(
        db,
        action="admin_permission_override",
        resource_type="user_permission",
        resource_id=f"{user.id}:{perm.code}",
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        outcome="success",
        details={"effect": payload.effect},
    )
    db.commit()
    return _user_out(db, user)


@router.get("/roles")
def list_roles_and_permissions(
    _ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ensure_roles_and_permissions(db)
    roles = list(db.scalars(select(Role).order_by(Role.id.asc())).all())
    perms = list(db.scalars(select(Permission).order_by(Permission.code.asc())).all())
    links = list(db.scalars(select(RolePermission)).all())
    perm_by_id = {p.id: p.code for p in perms}
    role_map: dict[int, list[str]] = {}
    for lk in links:
        role_map.setdefault(lk.role_id, []).append(perm_by_id[lk.permission_id])
    return {
        "roles": [
            {
                "id": r.id,
                "code": r.code,
                "name": r.name,
                "description": r.description,
                "portal_prefix": r.portal_prefix,
                "permissions": sorted(role_map.get(r.id, [])),
            }
            for r in roles
        ],
        "permissions": [
            {
                "id": p.id,
                "code": p.code,
                "name": p.name,
                "resource": p.resource,
                "action": p.action,
                "description": p.description,
            }
            for p in perms
        ],
    }


@router.get("/sessions")
def list_active_sessions(
    _ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(UserSession, User)
        .join(User, UserSession.user_id == User.id)
        .order_by(UserSession.id.desc())
        .limit(100)
    ).all()
    now = datetime.now(timezone.utc)
    return [
        {
            "id": s.id,
            "session_id_hex": s.session_id_hex,
            "user_id": u.id,
            "username": u.username,
            "role_code": u.role_code,
            "mfa_verified": s.mfa_verified,
            "is_revoked": s.is_revoked,
            "is_expired": s.expires_at <= now,
            "ip_address": s.ip_address,
            "last_seen_at": s.last_seen_at.isoformat(),
            "expires_at": s.expires_at.isoformat(),
        }
        for s, u in rows
    ]


@router.post("/sessions/{session_id}/revoke")
def revoke_session_by_id(
    session_id: int,
    ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sess = db.get(UserSession, session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    sess.is_revoked = True
    record_audit_log(
        db,
        action="admin_session_revoked",
        resource_type="user_session",
        resource_id=sess.session_id_hex,
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        outcome="success",
    )
    db.commit()
    return {"revoked": True, "session_id": session_id}


@router.get("/audit")
def list_global_audit_logs(
    outcome: str | None = Query(default=None),
    role_code: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if outcome:
        stmt = stmt.where(AuditLog.outcome == outcome)
    if role_code:
        stmt = stmt.where(AuditLog.actor_role == role_code)
    logs = list(db.scalars(stmt).all())
    return [
        {
            "id": lg.id,
            "actor_username": lg.actor_username,
            "actor_role": lg.actor_role,
            "action": lg.action,
            "resource_type": lg.resource_type,
            "resource_id": lg.resource_id,
            "centre_id": lg.centre_id,
            "outcome": lg.outcome,
            "ip_address": lg.ip_address,
            "details": lg.details,
            "created_at": lg.created_at.isoformat(),
        }
        for lg in logs
    ]


@router.get("/incidents")
def list_global_incidents(
    _ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Incident, Centre)
        .join(Centre, Incident.centre_id == Centre.id)
        .order_by(Incident.id.desc())
        .limit(100)
    ).all()
    return [
        {
            "id": inc.id,
            "incident_code": inc.incident_code,
            "centre_id": inc.centre_id,
            "centre_code": ctr.code,
            "severity": inc.severity,
            "category": inc.category,
            "title": inc.title,
            "description": inc.description,
            "status": inc.status,
            "created_at": inc.created_at.isoformat(),
        }
        for inc, ctr in rows
    ]


@router.patch("/centres/{centre_id}")
def admin_update_centre(
    centre_id: int,
    payload: CentreUpdateIn,
    ctx: AuthContext = Depends(require_super_admin_ctx),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    centre = db.get(Centre, centre_id)
    if centre is None:
        raise HTTPException(status_code=404, detail="Centre not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(centre, k, v)
    record_audit_log(
        db,
        action="admin_centre_updated",
        resource_type="centre",
        resource_id=centre.id,
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        centre_id=centre.id,
        outcome="success",
    )
    db.commit()
    db.refresh(centre)
    return {
        "id": centre.id,
        "code": centre.code,
        "name": centre.name,
        "city": centre.city,
        "region": centre.region,
        "capacity": centre.capacity,
        "connectivity_mode": centre.connectivity_mode,
        "is_active": centre.is_active,
    }
