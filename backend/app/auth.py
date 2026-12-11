from __future__ import annotations

from dataclasses import dataclass, field
import hmac
from typing import Callable

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db, get_session_factory
from app.models import Invigilator, Student, Trustee, User, UserSession
from app.services.rbac_service import (
    ensure_roles_and_permissions,
    get_effective_permissions,
    record_audit_log,
    resolve_session_user,
)
from app.services.trustee_service import authenticate_trustee_token

ROLE_ALLOWED_API_PREFIXES: dict[str, tuple[str, ...]] = {
    "EXAM_TRUSTEE": ("/api/trustee", "/api/auth", "/api/health"),
    "SETTER": ("/api/setter", "/api/auth", "/api/health"),
    "CENTRE_ADMIN": ("/api/centre", "/api/auth", "/api/health"),
    "INVIGILATOR": ("/api/invigilator", "/api/auth", "/api/health"),
    "STUDENT": ("/api/student", "/api/auth", "/api/health"),
    "INVESTIGATOR": (
        "/api/forensics",
        "/api/traceability",
        "/api/pulse",
        "/api/exposure",
        "/api/radar",
        "/api/watermark",
        "/api/metrics",
        "/api/chaos",
        "/api/auth",
        "/api/health",
    ),
}


@dataclass
class AuthContext:
    actor_type: str  # "user_session" | "admin_custodian_token" | "trustee_token"
    role_code: str
    user: User | None = None
    session: UserSession | None = None
    trustee: Trustee | None = None
    invigilator: Invigilator | None = None
    student: Student | None = None
    permissions: set[str] = field(default_factory=set)
    raw_token: str | None = None


def extract_auth_tokens(
    authorization: str | None,
    x_admin_token: str | None = None,
    x_trustee_token: str | None = None,
    x_session_token: str | None = None,
) -> tuple[str | None, str | None]:
    """Return (kind_hint, token). kind_hint is 'admin' | 'trustee' | 'session' | 'bearer'."""
    if x_trustee_token:
        return "trustee", x_trustee_token.strip()
    if x_admin_token:
        return "admin", x_admin_token.strip()
    if x_session_token:
        return "session", x_session_token.strip()
    if authorization:
        low = authorization.lower()
        if low.startswith("trustee "):
            return "trustee", authorization[8:].strip()
        if low.startswith("bearer "):
            tok = authorization[7:].strip()
            if tok.startswith("gpsess_"):
                return "session", tok
            return "bearer", tok
    return None, None


def resolve_auth_context(
    db: Session,
    *,
    authorization: str | None = None,
    x_admin_token: str | None = None,
    x_trustee_token: str | None = None,
    x_session_token: str | None = None,
) -> AuthContext | None:
    kind, tok = extract_auth_tokens(authorization, x_admin_token, x_trustee_token, x_session_token)
    if not tok:
        return None

    expected_admin = settings.resolve_admin_api_token()

    # Explicit admin token or bearer admin custodian token
    if kind in ("admin", "bearer") and hmac.compare_digest(
        tok.encode("utf-8"), expected_admin.encode("utf-8")
    ):
        return AuthContext(
            actor_type="admin_custodian_token",
            role_code="SUPER_ADMIN",
            permissions={"*"},
            raw_token=tok,
        )

    # User session token (unified multi-portal login)
    if kind in ("session", "bearer"):
        sess_res = resolve_session_user(db, tok)
        if sess_res is not None:
            user, sess = sess_res
            ensure_roles_and_permissions(db)
            perms = get_effective_permissions(db, user)
            tr = db.get(Trustee, user.trustee_id) if user.trustee_id else None
            inv = (
                db.scalar(select(Invigilator).where(Invigilator.user_id == user.id))
                if user.role_code == "INVIGILATOR"
                else None
            )
            stu = (
                db.scalar(select(Student).where(Student.user_id == user.id))
                if user.role_code == "STUDENT"
                else None
            )
            return AuthContext(
                actor_type="user_session",
                role_code=user.role_code,
                user=user,
                session=sess,
                trustee=tr,
                invigilator=inv,
                student=stu,
                permissions=perms,
                raw_token=tok,
            )

    # Dedicated trustee token (dev CLI / hardware trustee key)
    if kind in ("trustee", "bearer"):
        trustee = authenticate_trustee_token(db, tok)
        if trustee is not None:
            if trustee.status != "active":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Trustee {trustee.code} account/key is revoked.",
                )
            linked_user = db.scalar(select(User).where(User.trustee_id == trustee.id))
            if linked_user is not None and (linked_user.status != "active" or not linked_user.is_active):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Trustee {trustee.code} user account is suspended.",
                )
            ensure_roles_and_permissions(db)
            perms = (
                get_effective_permissions(db, linked_user)
                if linked_user
                else {
                    "trustee.requests.read",
                    "trustee.requests.decide",
                    "trustee.integrity.verify",
                    "audit.read_global",
                }
            )
            return AuthContext(
                actor_type="trustee_token",
                role_code="EXAM_TRUSTEE",
                user=linked_user,
                trustee=trustee,
                permissions=perms,
                raw_token=tok,
            )

    return None


def require_authenticated_context(
    request: Request,
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None),
    x_trustee_token: str | None = Header(default=None),
    x_session_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> AuthContext:
    kind, tok = extract_auth_tokens(authorization, x_admin_token, x_trustee_token, x_session_token)
    if not tok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    ctx = resolve_auth_context(
        db,
        authorization=authorization,
        x_admin_token=x_admin_token,
        x_trustee_token=x_trustee_token,
        x_session_token=x_session_token,
    )
    if ctx is None:
        # Distinguish suspended/expired session cleanly without leaking details
        if kind in ("session", "bearer") and tok.startswith("gpsess_"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session is expired, revoked, or belongs to a suspended account.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials.",
        )
    return ctx


def require_role(
    *allowed_roles: str,
    permission: str | None = None,
) -> Callable[..., AuthContext]:
    def _dep(
        request: Request,
        ctx: AuthContext = Depends(require_authenticated_context),
        db: Session = Depends(get_db),
    ) -> AuthContext:
        if ctx.role_code not in allowed_roles:
            record_audit_log(
                db,
                action="access_denied_role",
                resource_type="api_route",
                resource_id=request.url.path,
                actor_user=ctx.user,
                actor_role=ctx.role_code,
                outcome="denied",
                ip_address=request.client.host if request.client else None,
                details={"required_roles": list(allowed_roles)},
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role {ctx.role_code} is not permitted to access this resource.",
            )
        if permission and "*" not in ctx.permissions and permission not in ctx.permissions:
            record_audit_log(
                db,
                action="access_denied_permission",
                resource_type="api_route",
                resource_id=request.url.path,
                actor_user=ctx.user,
                actor_role=ctx.role_code,
                outcome="denied",
                ip_address=request.client.host if request.client else None,
                details={"required_permission": permission},
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission '{permission}'.",
            )
        return ctx

    return _dep


def require_super_admin_ctx(
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN")),
) -> AuthContext:
    return ctx


def require_admin_custodian(
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None),
    x_trustee_token: str | None = Header(default=None),
    x_session_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> str:
    """
    Authenticate SUPER_ADMIN custodian actions via:
    - Custodian admin token (`X-Admin-Token` / `Authorization: Bearer <admin_token>`)
    - Or active SUPER_ADMIN UserSession (`Authorization: Bearer gpsess_...`).
    Explicitly rejects EXAM_TRUSTEE, SETTER, CENTRE_ADMIN, INVIGILATOR, and STUDENT credentials.
    """
    if x_trustee_token is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Role EXAM_TRUSTEE is not permitted to perform SUPER_ADMIN actions.",
        )

    kind, token = extract_auth_tokens(authorization, x_admin_token, x_trustee_token, x_session_token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrative authorization token required.",
        )

    expected_token = settings.resolve_admin_api_token()
    if hmac.compare_digest(token.encode("utf-8"), expected_token.encode("utf-8")):
        return "SUPER_ADMIN"

    sess_res = resolve_session_user(db, token)
    if sess_res is not None:
        user, _ = sess_res
        if user.role_code != "SUPER_ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role {user.role_code} is not permitted to perform SUPER_ADMIN actions.",
            )
        return "SUPER_ADMIN"

    if token.startswith("gpsess_"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is expired, revoked, or account is suspended.",
        )

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Invalid administrative authorization token.",
    )


def require_exam_trustee(
    authorization: str | None = Header(default=None),
    x_trustee_token: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None),
    x_session_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Trustee:
    """
    Authenticate an independent EXAM_TRUSTEE credential via either:
    - Independent trustee access token (`X-Trustee-Token` / `Authorization: Trustee ...`), OR
    - Active EXAM_TRUSTEE UserSession linked to a registered Trustee.
    Explicitly rejects SUPER_ADMIN credentials, revoked trustees, and non-trustee roles.
    """
    if x_admin_token is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SUPER_ADMIN credentials cannot authenticate as EXAM_TRUSTEE.",
        )

    kind, token = extract_auth_tokens(authorization, x_admin_token, x_trustee_token, x_session_token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Trustee authentication token required (X-Trustee-Token or Trustee session).",
        )

    expected_admin = settings.resolve_admin_api_token()
    if hmac.compare_digest(token.encode("utf-8"), expected_admin.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SUPER_ADMIN credentials cannot authenticate as EXAM_TRUSTEE.",
        )

    # Check unified session token first if present
    sess_res = resolve_session_user(db, token)
    if sess_res is not None:
        user, _ = sess_res
        if user.role_code != "EXAM_TRUSTEE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role {user.role_code} cannot authenticate as EXAM_TRUSTEE.",
            )
        tr = db.get(Trustee, user.trustee_id) if user.trustee_id else None
        if tr is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No registered Trustee identity linked to this account.",
            )
        if tr.status != "active":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Trustee {tr.code} account/key is revoked.",
            )
        return tr

    if token.startswith("gpsess_"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired, revoked, or account suspended.",
        )

    trustee = authenticate_trustee_token(db, token)
    if trustee is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid EXAM_TRUSTEE authentication credential.",
        )
    if trustee.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Trustee {trustee.code} account/key is revoked.",
        )
    linked_user = db.scalar(select(User).where(User.trustee_id == trustee.id))
    if linked_user is not None and (linked_user.status != "active" or not linked_user.is_active):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Trustee {trustee.code} account is suspended.",
        )
    return trustee


def require_setter_ctx(
    ctx: AuthContext = Depends(require_role("SETTER")),
) -> AuthContext:
    if ctx.user is None or ctx.user.setter_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Setter profile linkage missing for this account.",
        )
    return ctx


def require_centre_admin_ctx(
    ctx: AuthContext = Depends(require_role("CENTRE_ADMIN")),
) -> AuthContext:
    if ctx.user is None or ctx.user.centre_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Assigned centre linkage missing for this Centre Administrator account.",
        )
    return ctx


def require_invigilator_ctx(
    ctx: AuthContext = Depends(require_role("INVIGILATOR")),
) -> AuthContext:
    if ctx.user is None or ctx.user.centre_id is None or ctx.invigilator is None or not ctx.invigilator.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active Invigilator profile missing for this account.",
        )
    return ctx


def require_student_ctx(
    ctx: AuthContext = Depends(require_role("STUDENT")),
) -> AuthContext:
    if ctx.user is None or ctx.user.centre_id is None or ctx.student is None or not ctx.student.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active Candidate/Student profile missing for this account.",
        )
    return ctx


async def rbac_boundary_middleware(request: Request, call_next):
    """
    Enforce strict server-side multi-portal isolation before route execution:
    - EXAM_TRUSTEE credentials can access only `/api/trustee*`, `/api/auth*`, `/api/health`.
    - SETTER credentials can access only `/api/setter*`, `/api/auth*`, `/api/health`.
    - CENTRE_ADMIN credentials can access only `/api/centre*`, `/api/auth*`, `/api/health`.
    - INVIGILATOR credentials can access only `/api/invigilator*`, `/api/auth*`, `/api/health`.
    - STUDENT credentials can access only `/api/student*`, `/api/auth*`, `/api/health`.
    """
    if request.method == "OPTIONS":
        return await call_next(request)

    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)

    if path == "/api/health" or path.startswith("/api/auth") or path.startswith("/api/whistleblower"):
        return await call_next(request)

    auth_hdr = request.headers.get("authorization", "")
    x_trustee = request.headers.get("x-trustee-token")
    x_session = request.headers.get("x-session-token")

    # 1. Explicit trustee header / scheme
    if (x_trustee or auth_hdr.lower().startswith("trustee ")) and not path.startswith("/api/trustee"):
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "detail": (
                    "Access denied for role EXAM_TRUSTEE: trustees cannot access question content, "
                    "answer keys, paper generation, centre assignments, exam configuration, or Super Admin endpoints."
                )
            },
        )

    # 2. Extract bearer/session/trustee token and inspect role boundaries
    _, raw_tok = extract_auth_tokens(auth_hdr, None, x_trustee, x_session)
    if raw_tok:
        expected_admin = settings.resolve_admin_api_token()
        if not hmac.compare_digest(raw_tok.encode("utf-8"), expected_admin.encode("utf-8")):
            with get_session_factory()() as db:
                if raw_tok.startswith("gpsess_"):
                    sess_res = resolve_session_user(db, raw_tok)
                    if sess_res is None:
                        return JSONResponse(
                            status_code=status.HTTP_401_UNAUTHORIZED,
                            content={"detail": "Session is expired, revoked, or belongs to a suspended account."},
                        )
                    user, _ = sess_res
                    allowed_prefixes = ROLE_ALLOWED_API_PREFIXES.get(user.role_code)
                    if allowed_prefixes is not None and not path.startswith(allowed_prefixes):
                        record_audit_log(
                            db,
                            action="boundary_denied",
                            resource_type="api_route",
                            resource_id=path,
                            actor_user=user,
                            outcome="denied",
                            ip_address=request.client.host if request.client else None,
                            commit=True,
                        )
                        return JSONResponse(
                            status_code=status.HTTP_403_FORBIDDEN,
                            content={
                                "detail": f"Access denied for role {user.role_code}: route {path} is outside authorized portal scope."
                            },
                        )
                elif not path.startswith("/api/trustee"):
                    if authenticate_trustee_token(db, raw_tok) is not None:
                        return JSONResponse(
                            status_code=status.HTTP_403_FORBIDDEN,
                            content={
                                "detail": (
                                    "Access denied for role EXAM_TRUSTEE: trustees cannot access question content, "
                                    "answer keys, paper generation, centre assignments, exam configuration, or Super Admin endpoints."
                                )
                            },
                        )

    return await call_next(request)


# Preserve backwards-compatible symbol name imported elsewhere
trustee_boundary_middleware = rbac_boundary_middleware
