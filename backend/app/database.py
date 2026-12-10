from __future__ import annotations

import atexit
import logging
from pathlib import Path
from typing import Any, Generator

from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, pool, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BACKEND_DIR, settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


_pg_server = None
_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None
_db_lifecycle_state: str = "starting"
_db_lifecycle_detail: str | None = None

MIGRATION_ADVISORY_LOCK_ID = 884210091


def get_alembic_config(database_url: str | None = None) -> AlembicConfig:
    alembic_cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    if database_url:
        alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    return alembic_cfg


def _read_current_db_heads(conn) -> set[str]:
    has_table = conn.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = current_schema() AND table_name = 'alembic_version')"
        )
    ).scalar_one()
    if not has_table:
        return set()
    rows = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    return {str(r) for r in rows if r}


def run_alembic_migrations(database_url: str) -> str:
    """
    Apply all pending Alembic migrations up to head under an exclusive PostgreSQL
    advisory lock so concurrent worker startups or CLI runs never race or corrupt
    migration state. Raises RuntimeError if post-migration verification fails.
    """
    alembic_cfg = get_alembic_config(database_url)
    script_dir = ScriptDirectory.from_config(alembic_cfg)
    expected_heads = set(script_dir.get_heads())

    lock_engine = create_engine(
        database_url,
        poolclass=pool.NullPool,
        isolation_level="AUTOCOMMIT",
        future=True,
    )
    try:
        with lock_engine.connect() as lock_conn:
            lock_conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_ADVISORY_LOCK_ID})
            try:
                current_heads = _read_current_db_heads(lock_conn)
                if current_heads != expected_heads:
                    alembic_cfg.attributes["locked_by_caller"] = True
                    command.upgrade(alembic_cfg, "head")
                    current_heads = _read_current_db_heads(lock_conn)
                    if current_heads != expected_heads:
                        raise RuntimeError(
                            f"Alembic upgrade completed but DB revision {sorted(current_heads)} "
                            f"still differs from expected head {sorted(expected_heads)}."
                        )
                head_label = sorted(current_heads)[0] if current_heads else (script_dir.get_current_head() or "")
                logger.info("PostgreSQL schema verified at head (%s).", head_label)
                return head_label
            finally:
                try:
                    lock_conn.execute(
                        text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_ADVISORY_LOCK_ID}
                    )
                except Exception as unlock_exc:  # pragma: no cover
                    logger.warning("Failed to release migration advisory lock: %s", unlock_exc)
    finally:
        lock_engine.dispose()


def set_db_lifecycle_state(state: str, detail: str | None = None) -> None:
    global _db_lifecycle_state, _db_lifecycle_detail
    _db_lifecycle_state = state
    _db_lifecycle_detail = detail


def _ensure_database_exists(base_uri: str, db_name: str) -> str:
    """Create target database in pgserver if it does not exist yet."""
    import psycopg

    # pgserver returns postgresql://postgres:@localhost:port/postgres
    with psycopg.connect(base_uri, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{db_name}"')
    if "/postgres" in base_uri:
        return base_uri.rsplit("/postgres", 1)[0] + f"/{db_name}"
    return base_uri


def _prestart_existing_cluster_with_external_log(target_dir: Path) -> None:
    """
    On Windows, pgserver places its `-l` logfile inside PGDATA (`<pgdata>/log`).
    If a prior process crashed, Postgres crash-recovery fsyncs PGDATA and hits a
    sharing violation on `./log`. Pre-starting an existing cluster with the logfile
    outside PGDATA avoids that Windows sharing violation completely.
    """
    import platform
    import socket
    from pgserver._commands import pg_ctl
    from pgserver.utils import PostmasterInfo

    if platform.system() != "Windows":
        return
    if not (target_dir / "PG_VERSION").exists():
        return

    pinfo = PostmasterInfo.read_from_pgdata(target_dir)
    if pinfo is not None and pinfo.is_running():
        return

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    external_log = target_dir.parent / f"{target_dir.name}.log"
    pg_ctl_args = [
        "-w",
        "-o", '-h "127.0.0.1"',
        "-o", f"-p {port}",
        "-l", str(external_log),
        "start",
    ]
    pg_ctl(pg_ctl_args, pgdata=target_dir, timeout=30)


def resolve_database_url(data_dir: str | None = None, db_name: str | None = None) -> str:
    """Return configured PostgreSQL URL or start an embedded local PostgreSQL cluster."""
    global _pg_server

    if settings.database_url:
        url = settings.database_url
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    target_dir = Path(data_dir or settings.pg_data_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_db = db_name or settings.database_name

    if _pg_server is None:
        import pgserver

        logger.info("Starting local PostgreSQL server in %s", target_dir)
        _prestart_existing_cluster_with_external_log(target_dir)
        _pg_server = pgserver.get_server(str(target_dir))
        atexit.register(shutdown_embedded_postgres)

    base_uri = _pg_server.get_uri()
    target_uri = _ensure_database_exists(base_uri, target_db)
    if target_uri.startswith("postgresql://"):
        target_uri = target_uri.replace("postgresql://", "postgresql+psycopg://", 1)
    return target_uri


def shutdown_embedded_postgres() -> None:
    global _pg_server
    if _pg_server is not None:
        try:
            _pg_server.cleanup()
        except Exception as exc:  # pragma: no cover
            logger.warning("Failed to clean up pgserver: %s", exc)
        _pg_server = None


def init_engine(database_url: str | None = None) -> Engine:
    global _engine, _SessionLocal
    if _engine is not None and database_url is None:
        return _engine

    url = database_url or resolve_database_url()
    _engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        future=True,
    )
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return _engine


def get_engine() -> Engine:
    if _engine is None:
        return init_engine()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _SessionLocal is None:
        init_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def check_postgres_health() -> str:
    engine = get_engine()
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version()")).scalar_one()
    return str(version)


def get_database_health() -> dict[str, Any]:
    """
    Inspect live PostgreSQL connectivity and Alembic migration head alignment.
    Returns structured status without mutating database state.
    """
    alembic_cfg = get_alembic_config()
    script_dir = ScriptDirectory.from_config(alembic_cfg)
    expected_heads = set(script_dir.get_heads())
    head_rev = script_dir.get_current_head()

    if _db_lifecycle_state == "starting":
        return {
            "status": "starting",
            "db_state": "starting",
            "database": "postgresql",
            "postgres_version": "",
            "alembic_revision": None,
            "alembic_head": head_rev,
            "migrations_current": False,
            "detail": _db_lifecycle_detail or "Backend database initialization in progress.",
        }

    if _db_lifecycle_state == "error" and _engine is None:
        return {
            "status": "error",
            "db_state": "error",
            "database": "postgresql",
            "postgres_version": "",
            "alembic_revision": None,
            "alembic_head": head_rev,
            "migrations_current": False,
            "detail": _db_lifecycle_detail or "Database initialization failed.",
        }

    if _engine is None:
        return {
            "status": "offline",
            "db_state": "offline",
            "database": "postgresql",
            "postgres_version": "",
            "alembic_revision": None,
            "alembic_head": head_rev,
            "migrations_current": False,
            "detail": _db_lifecycle_detail or "PostgreSQL engine is not initialized.",
        }

    try:
        with _engine.connect() as conn:
            version = str(conn.execute(text("SELECT version()")).scalar_one())
            current_heads = _read_current_db_heads(conn)
            current_rev = ", ".join(sorted(current_heads)) if current_heads else None
    except SQLAlchemyError as exc:
        msg = str(exc.orig) if getattr(exc, "orig", None) is not None else str(exc)
        lower_msg = msg.lower()
        is_offline = any(
            marker in lower_msg
            for marker in ("connection refused", "could not connect", "server closed", "timeout")
        )
        return {
            "status": "offline" if is_offline else "error",
            "db_state": "offline" if is_offline else "error",
            "database": "postgresql",
            "postgres_version": "",
            "alembic_revision": None,
            "alembic_head": head_rev,
            "migrations_current": False,
            "detail": msg,
        }
    except Exception as exc:
        return {
            "status": "error",
            "db_state": "error",
            "database": "postgresql",
            "postgres_version": "",
            "alembic_revision": None,
            "alembic_head": head_rev,
            "migrations_current": False,
            "detail": str(exc),
        }

    migrations_current = bool(current_heads) and current_heads == expected_heads
    if not migrations_current:
        return {
            "status": "migration_required",
            "db_state": "migration_required",
            "database": "postgresql",
            "postgres_version": version.split(",")[0],
            "alembic_revision": current_rev,
            "alembic_head": head_rev,
            "migrations_current": False,
            "detail": f"Database schema revision ({current_rev}) differs from head ({head_rev}).",
        }

    return {
        "status": "ok",
        "db_state": "online",
        "database": "postgresql",
        "postgres_version": version.split(",")[0],
        "alembic_revision": current_rev,
        "alembic_head": head_rev,
        "migrations_current": True,
        "detail": None,
    }
