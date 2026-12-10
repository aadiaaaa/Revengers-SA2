from __future__ import annotations

from pathlib import Path
import shutil
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.database import shutdown_embedded_postgres
from app.main import app


@pytest.fixture(scope="session")
def test_pg_dir():
    tmp_dir = tempfile.mkdtemp(prefix="ghost_paper_test_pg_")
    yield tmp_dir
    shutdown_embedded_postgres()
    shutil.rmtree(tmp_dir, ignore_errors=True)


@pytest.fixture(scope="session")
def client(test_pg_dir: str):
    pkg_tmp = tempfile.mkdtemp(prefix="ghost_paper_test_pkgs_")
    keys_tmp = tempfile.mkdtemp(prefix="ghost_paper_test_keys_")
    comm_tmp = tempfile.mkdtemp(prefix="ghost_paper_test_commitments_")
    trustee_tmp = tempfile.mkdtemp(prefix="ghost_paper_test_trustees_")
    secrets_tmp = tempfile.mkdtemp(prefix="ghost_paper_test_secrets_")
    vaults_tmp = tempfile.mkdtemp(prefix="ghost_paper_test_vaults_")
    settings.pg_data_dir = test_pg_dir
    settings.database_name = "ghost_paper_test"
    settings.package_storage_dir = pkg_tmp
    settings.signing_keys_dir = keys_tmp
    settings.commitment_archive_dir = comm_tmp
    settings.trustee_keys_dir = trustee_tmp
    settings.trustee_secrets_dir = secrets_tmp
    settings.centre_vaults_dir = vaults_tmp
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        shutil.rmtree(pkg_tmp, ignore_errors=True)
        shutil.rmtree(keys_tmp, ignore_errors=True)
        shutil.rmtree(comm_tmp, ignore_errors=True)
        shutil.rmtree(trustee_tmp, ignore_errors=True)
        shutil.rmtree(secrets_tmp, ignore_errors=True)
        shutil.rmtree(vaults_tmp, ignore_errors=True)


class _AdminClientProxy:
    """Thin TestClient wrapper injecting SUPER_ADMIN custodian header for Feature 1-4 tests."""

    def __init__(self, inner: TestClient) -> None:
        self._inner = inner

    def _hdrs(self, headers: dict[str, str] | None) -> dict[str, str]:
        merged = {"X-Admin-Token": settings.resolve_admin_api_token()}
        if headers:
            merged.update(headers)
        return merged

    def get(self, url: str, **kwargs):
        kwargs["headers"] = self._hdrs(kwargs.get("headers"))
        return self._inner.get(url, **kwargs)

    def post(self, url: str, **kwargs):
        kwargs["headers"] = self._hdrs(kwargs.get("headers"))
        return self._inner.post(url, **kwargs)

    def patch(self, url: str, **kwargs):
        kwargs["headers"] = self._hdrs(kwargs.get("headers"))
        return self._inner.patch(url, **kwargs)

    def put(self, url: str, **kwargs):
        kwargs["headers"] = self._hdrs(kwargs.get("headers"))
        return self._inner.put(url, **kwargs)

    def delete(self, url: str, **kwargs):
        kwargs["headers"] = self._hdrs(kwargs.get("headers"))
        return self._inner.delete(url, **kwargs)


@pytest.fixture(scope="session")
def admin_client(client: TestClient) -> _AdminClientProxy:
    return _AdminClientProxy(client)
