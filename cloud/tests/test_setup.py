import os
import uuid

import pytest
from munshi_cloud.secrets import load_dotenv_for_development
from munshi_cloud.setup import SetupOptions, _redact_url, run_doctor, run_setup, write_env_file
from munshi_cloud.store import Store

PG = os.environ.get("MUNSHI_TEST_DATABASE_URL", "").strip()


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for key in ("MUNSHI_DATABASE_URL", "MUNSHI_DATABASE_SCHEMA_PREFIX", "MUNSHI_STAFF_PASSWORD", "MUNSHI_ENV", "MUNSHI_REDIS_URL"):
        monkeypatch.delenv(key, raising=False)


def test_setup_on_sqlite_creates_everything_and_is_safe_to_repeat(tmp_path):
    options = SetupOptions(sqlite_path=str(tmp_path / "shop.sqlite"), env_file=str(tmp_path / ".env"), admin_username="boss")
    first = run_setup(options)
    assert first.ok, [s for s in first.steps if not s.ok]
    assert first.generated_password and len(first.generated_password) >= 20
    store = Store(str(tmp_path / "shop.sqlite"))
    assert store.user_by_username("boss")["role"] == "staff"
    store.close()
    env_text = (tmp_path / ".env").read_text()
    assert "MUNSHI_ENV=development" in env_text and "MUNSHI_DB_PATH=" in env_text
    second = run_setup(options)
    assert second.ok and second.generated_password is None                      # the account is left alone, no new password
    assert "already exists" in [s.detail for s in second.steps if s.name == "Operator account"][0]


def test_the_password_comes_from_the_environment_when_given_and_must_be_long_enough(tmp_path, monkeypatch):
    monkeypatch.setenv("MUNSHI_STAFF_PASSWORD", "short")
    bad = run_setup(SetupOptions(sqlite_path=str(tmp_path / "a.sqlite"), env_file=str(tmp_path / ".env")))
    assert not bad.ok and "at least" in bad.steps[-1].detail
    monkeypatch.setenv("MUNSHI_STAFF_PASSWORD", "a-long-enough-password")
    good = run_setup(SetupOptions(sqlite_path=str(tmp_path / "b.sqlite"), env_file=str(tmp_path / ".env")))
    assert good.ok and good.generated_password is None


def test_a_dotenv_file_is_refused_for_production_setup(tmp_path):
    result = run_setup(SetupOptions(sqlite_path=str(tmp_path / "p.sqlite"), env_file=str(tmp_path / ".env"), environment="production"))
    assert not result.ok and ".env" in result.steps[0].detail and not (tmp_path / ".env").exists()


def test_env_file_writer_never_changes_existing_values_and_hides_nothing_from_the_report(tmp_path):
    path = tmp_path / "munshi.env"
    path.write_text("MUNSHI_ENV=staging\nOPENAI_API_KEY=keep-me", encoding="utf-8")
    added, kept = write_env_file(str(path), {"MUNSHI_ENV": "production", "MUNSHI_DB_PATH": "x.sqlite", "EMPTY": ""})
    assert added == ["MUNSHI_DB_PATH"] and kept == ["MUNSHI_ENV"]
    text = path.read_text()
    assert "MUNSHI_ENV=staging" in text and "OPENAI_API_KEY=keep-me" in text and "MUNSHI_DB_PATH=x.sqlite" in text and "EMPTY" not in text


def test_dotenv_loader_for_development(tmp_path):
    path = tmp_path / ".env"
    path.write_text('# comment\nMUNSHI_DB_PATH="my shop.sqlite"   # trailing\nOPENAI_API_KEY=sk-test\nALREADY=from-file\nbroken line\n', encoding="utf-8")
    env = {"ALREADY": "from-process"}
    assert sorted(load_dotenv_for_development(path, env)) == ["MUNSHI_DB_PATH", "OPENAI_API_KEY"]
    assert env["MUNSHI_DB_PATH"] == "my shop.sqlite" and env["ALREADY"] == "from-process"
    prod = {"MUNSHI_ENV": "production"}
    assert load_dotenv_for_development(path, prod) == [] and "OPENAI_API_KEY" not in prod
    path.write_text("MUNSHI_ENV=staging\nOPENAI_API_KEY=sk-test", encoding="utf-8")
    assert load_dotenv_for_development(path, {}) == []                              # the file itself declares a non-development environment


def test_passwords_are_masked_in_reports():
    assert _redact_url("postgresql://munshi:s3cret@db.example:5432/munshi") == "postgresql://munshi:***@db.example:5432/munshi"


def test_doctor_reports_without_secrets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    steps = {s.name.split(" ")[0]: s for s in run_doctor({"MUNSHI_DB_PATH": str(tmp_path / "none.sqlite"), "OPENAI_API_KEY": "sk-secret-value"})}
    assert not steps["SQLite"].ok and "run setup" in steps["SQLite"].detail
    assert steps["Provider"].ok and "OPENAI_API_KEY" in steps["Provider"].detail and "sk-secret-value" not in str(steps)


@pytest.mark.skipif(not PG, reason="MUNSHI_TEST_DATABASE_URL is not set")
def test_setup_creates_a_postgres_database_and_applies_migrations(tmp_path):
    import psycopg
    from psycopg.conninfo import make_conninfo

    name = f"munshi_setup_{uuid.uuid4().hex[:8]}"
    url = make_conninfo(PG, dbname=name)
    try:
        refused = run_setup(SetupOptions(database_url=url, env_file=str(tmp_path / ".env"), create_database=False))
        assert not refused.ok and "does not exist" in refused.steps[0].detail
        result = run_setup(SetupOptions(database_url=url, env_file=str(tmp_path / ".env"), create_database=True))
        assert result.ok, [s for s in result.steps if not s.ok]
        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 2
            assert conn.execute("SELECT role FROM users WHERE username = 'admin'").fetchone()[0] == "staff"
        assert "MUNSHI_DATABASE_URL" in (tmp_path / ".env").read_text()
        assert run_setup(SetupOptions(database_url=url, env_file=str(tmp_path / ".env"))).ok            # again: nothing breaks
        assert not run_setup(SetupOptions(database_url=make_conninfo(PG, dbname="bad name; drop"), env_file=str(tmp_path / "x.env"), create_database=True)).ok
    finally:
        with psycopg.connect(make_conninfo(PG, dbname="postgres"), autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
