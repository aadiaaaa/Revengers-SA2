from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.auth import trustee_boundary_middleware
from app.config import settings
from app.database import (
    get_database_health,
    get_engine,
    get_session_factory,
    init_engine,
    resolve_database_url,
    run_alembic_migrations,
    set_db_lifecycle_state,
    shutdown_embedded_postgres,
)
from app.routers import (
    admin_users,
    auth_router,
    centre_portal,
    centres,
    crypto,
    dashboard,
    exams,
    exposure,
    factory,
    forensics,
    invigilator_portal,
    papers,
    pulse,
    questions,
    radar,
    registry,
    release,
    results,
    sentinel,
    setter_portal,
    setters,
    student_portal,
    offline_centre,
    operations_monitor,
    topics,
    traceability,
    trustee,
    watermark,
    whistleblower,
)
from app.services.rbac_service import ensure_roles_and_permissions, seed_dev_rbac_accounts

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_runtime_security()
    if settings.is_production:
        logger.info("Production security configuration verified from environment.")
    else:
        logger.info(
            "Development security secrets ready under %s (secrets are never logged).",
            settings.signing_keys_dir,
        )
    set_db_lifecycle_state("starting", "Connecting to PostgreSQL and applying migrations...")
    try:
        db_url = resolve_database_url()
        run_alembic_migrations(db_url)
        init_engine(db_url)
        with get_session_factory()() as db:
            ensure_roles_and_permissions(db)
            if not settings.is_production:
                seed_dev_rbac_accounts(db)
        set_db_lifecycle_state("online")
        logger.info("Connected to PostgreSQL and ensured schema at head.")
    except Exception as exc:
        set_db_lifecycle_state("error", str(exc))
        logger.exception("PostgreSQL startup failed: %s", exc)
        raise
    try:
        yield
    finally:
        set_db_lifecycle_state("offline", "Backend shutting down.")
        try:
            get_engine().dispose()
        except Exception:
            pass
        shutdown_embedded_postgres()


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description="VAYRON — Feature 1: Question Bank & Constraint-Aware Paper Factory",
    lifespan=lifespan,
)

app.middleware("http")(trustee_boundary_middleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(dashboard.router)
app.include_router(topics.router)
app.include_router(setters.router)
app.include_router(questions.router)
app.include_router(centres.router)
app.include_router(exams.router)
app.include_router(factory.router)
app.include_router(papers.router)
app.include_router(crypto.router)
app.include_router(registry.router)
app.include_router(release.router)
app.include_router(results.router)
app.include_router(sentinel.router)
app.include_router(forensics.router)
app.include_router(traceability.router)
app.include_router(pulse.router)
app.include_router(exposure.router)
app.include_router(radar.router)
app.include_router(watermark.router)
app.include_router(whistleblower.router)
app.include_router(auth_router.router)
app.include_router(admin_users.router)
app.include_router(setter_portal.router)
app.include_router(centre_portal.router)
app.include_router(invigilator_portal.router)
app.include_router(student_portal.router)
app.include_router(offline_centre.router)
app.include_router(operations_monitor.router)
app.include_router(operations_monitor.heartbeat_router)
app.include_router(trustee.router)


@app.get("/api/health")
def health_check():
    health = get_database_health()
    if health["db_state"] in ("starting", "offline", "error"):
        return JSONResponse(status_code=503, content=health)
    return health
