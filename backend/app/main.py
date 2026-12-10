from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import BACKEND_DIR, settings
from app.database import check_postgres_health, get_engine, init_engine, resolve_database_url, shutdown_embedded_postgres
from app.routers import centres, crypto, dashboard, exams, factory, papers, questions, registry, release, setters, topics

logger = logging.getLogger(__name__)


def run_alembic_migrations(database_url: str) -> None:
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(Path(BACKEND_DIR) / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(alembic_cfg, "head")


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
    db_url = resolve_database_url()
    init_engine(db_url)
    run_alembic_migrations(db_url)
    logger.info("Connected to PostgreSQL and ensured schema at head.")
    try:
        yield
    finally:
        try:
            get_engine().dispose()
        except Exception:
            pass
        shutdown_embedded_postgres()


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description="Ghost Paper 2.0 — Feature 1: Question Bank & Constraint-Aware Paper Factory",
    lifespan=lifespan,
)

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


@app.get("/api/health")
def health_check() -> dict[str, str]:
    pg_version = check_postgres_health()
    return {
        "status": "ok",
        "database": "postgresql",
        "postgres_version": pg_version.split(",")[0],
    }
