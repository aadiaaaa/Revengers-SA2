from __future__ import annotations

import atexit
import logging
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


_pg_server = None
_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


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
