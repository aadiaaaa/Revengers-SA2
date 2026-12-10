from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile

from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.config import BACKEND_DIR, Settings
from app.database import (
    get_alembic_config,
    get_database_health,
    get_engine,
    resolve_database_url,
    run_alembic_migrations,
)


def test_single_linear_alembic_head_and_cwd_independent_paths(monkeypatch, tmp_path: Path) -> None:
    cfg = get_alembic_config()
    script_dir = ScriptDirectory.from_config(cfg)
    heads = script_dir.get_heads()
    assert len(heads) == 1
    assert heads[0] == "009_student_exam_lifecycle"

    # Relative PG_DATA_DIR / key paths must anchor to BACKEND_DIR regardless of CWD
    monkeypatch.chdir(tmp_path)
    s = Settings(_env_file=None, pg_data_dir=".pgdata", signing_keys_dir=".keys")
    assert Path(s.pg_data_dir) == (BACKEND_DIR / ".pgdata").resolve()
    assert Path(s.signing_keys_dir) == (BACKEND_DIR / ".keys").resolve()


def test_concurrent_locked_migrations_and_truthful_health_check(client) -> None:
    db_url = resolve_database_url()
    assert client.get("/api/health").json()["alembic_revision"] == "009_student_exam_lifecycle"

    # Simulate 4 concurrent workers calling run_alembic_migrations simultaneously
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: run_alembic_migrations(db_url), range(4)))
    assert all(r == "009_student_exam_lifecycle" for r in results)

    health = get_database_health()
    assert health["db_state"] == "online"
    assert health["migrations_current"] is True
    assert health["alembic_revision"] == "009_student_exam_lifecycle"
    assert health["alembic_head"] == "009_student_exam_lifecycle"

    # Verify get_database_health never falsely reports online if DB revision lags head
    engine = get_engine()
    try:
        with engine.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num = '008_paper_lifecycle_pipeline'"))
        lagging_health = get_database_health()
        assert lagging_health["db_state"] == "migration_required"
        assert lagging_health["migrations_current"] is False
        assert lagging_health["alembic_revision"] == "008_paper_lifecycle_pipeline"
        assert lagging_health["alembic_head"] == "009_student_exam_lifecycle"
    finally:
        # Restore safely via real locked migration check/restore
        with engine.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num = '009_student_exam_lifecycle'"))
        assert get_database_health()["migrations_current"] is True
