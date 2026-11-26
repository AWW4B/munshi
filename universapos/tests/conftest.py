"""Isolated test fixtures. No test ever opens the development/live data folder."""
import os
import tempfile
from pathlib import Path

import pytest

_DEFAULT_TEST_DIR = tempfile.mkdtemp(prefix="universapos-tests-", dir="/tmp/opencode")
os.environ["POS_DATA_DIR"] = _DEFAULT_TEST_DIR
os.environ["POS_INITIAL_ADMIN_PASSWORD"] = "test-admin-password"
os.environ["AI_ENABLED"] = "false"

from app import db  # noqa: E402
from app.main import app  # noqa: E402
from app.security import create_session  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setattr(db, "DATA_DIR", data)
    monkeypatch.setattr(db, "DB_PATH", data / "universapos.db")
    monkeypatch.setattr(db, "BACKUP_DIR", data / "backups")
    monkeypatch.setattr(db, "FILES_DIR", data / "files")
    monkeypatch.setenv("POS_DATA_DIR", str(data))
    db.init_db()
    return data


@pytest.fixture
def client(isolated_db):
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def admin_auth(isolated_db):
    conn = db.connect()
    try:
        user = conn.execute("SELECT id FROM users WHERE username='admin'").fetchone()
        token = create_session(user["id"])
    finally:
        conn.close()
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def conn(isolated_db):
    connection = db.connect()
    try:
        yield connection
    finally:
        connection.close()
