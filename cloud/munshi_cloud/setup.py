"""Self-hosting: `munshi-cloud setup` and `munshi-cloud doctor` (product plan: anyone who has the product can stand up their own database and environment).

setup   Idempotent. Checks (or creates) the database, applies every migration and feature schema, creates the first operator account,
        and writes a configuration file. It never overwrites an existing value in that file and never prints a password it did not
        generate itself.
doctor  Read-only health report: environment, database, migrations, Redis, key service, provider keys (names only), plugins.

Neither command contacts an AI provider; `check-config` does that.
"""

from __future__ import annotations

import os
import re
import secrets
import stat
from dataclasses import dataclass, field
from pathlib import Path

from .secrets import SecretsError, environment

DB_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


@dataclass
class Step:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class SetupOptions:
    database_url: str = ""
    sqlite_path: str = "munshi-cloud.sqlite"
    create_database: bool = False
    admin_username: str = "admin"
    admin_password: str = ""          # empty: MUNSHI_STAFF_PASSWORD, or a generated one
    env_file: str = ".env"
    environment: str = "development"
    redis_url: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class SetupResult:
    steps: list[Step] = field(default_factory=list)
    generated_password: str | None = None

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.steps)

    def add(self, name: str, ok: bool, detail: str = "") -> bool:
        self.steps.append(Step(name, ok, detail))
        return ok


def _redact_url(url: str) -> str:
    return re.sub(r"//([^:/@]+):[^@]*@", r"//\1:***@", url)


def verify_postgres(url: str, create: bool = False) -> tuple[bool, str]:
    """Connect to the database in `url`; with `create`, create it first if it does not exist (needs the right to CREATE DATABASE)."""
    try:
        import psycopg
        from psycopg.conninfo import conninfo_to_dict, make_conninfo
    except ImportError:
        return False, "The psycopg package is not installed (pip install 'munshi-cloud[production]')."
    try:
        with psycopg.connect(url, connect_timeout=5) as conn:
            version = conn.execute("SHOW server_version").fetchone()[0]
            return True, f"connected to PostgreSQL {version}"
    except psycopg.OperationalError as exc:
        missing = "does not exist" in str(exc)
        if not (create and missing):
            return False, ("database does not exist; re-run with --create-database or create it yourself" if missing else f"could not connect ({type(exc).__name__})")
    info = conninfo_to_dict(url)
    name = info.get("dbname", "")
    if not DB_NAME.match(name):
        return False, "refusing to create a database with an unusual name; use letters, digits and underscores"
    try:
        admin = make_conninfo(url, dbname="postgres")
        with psycopg.connect(admin, autocommit=True, connect_timeout=5) as conn:
            conn.execute(f'CREATE DATABASE "{name}"')
        with psycopg.connect(url, connect_timeout=5) as conn:
            return True, f"created database {name}"
    except psycopg.Error as exc:
        return False, f"could not create the database ({type(exc).__name__}: check this user's rights)"


def _apply_schema(url: str, sqlite_path: str) -> tuple[bool, str]:
    """Build the whole application once so that every module creates its own tables, then close it."""
    from .api import STORE
    from .app import Settings, create_app

    saved = {k: os.environ.get(k) for k in ("MUNSHI_DATABASE_URL", "MUNSHI_DATABASE_SCHEMA_PREFIX")}
    try:
        if url:
            os.environ["MUNSHI_DATABASE_URL"] = url
        os.environ.pop("MUNSHI_DATABASE_SCHEMA_PREFIX", None)
        app = create_app(Settings(db_path=sqlite_path))
        store = app[STORE]
        versions = [r["version"] for r in store._all("SELECT version FROM schema_migrations ORDER BY version")]
        tables = store._one(
            "SELECT COUNT(*) AS n FROM sqlite_master WHERE type = 'table'" if store.dialect == "sqlite"
            else "SELECT COUNT(*) AS n FROM information_schema.tables WHERE table_schema = current_schema()")["n"]
        store.close()
        return True, f"{tables} tables, migrations applied up to {versions[-1] if versions else 'none'}"
    except Exception as exc:  # noqa: BLE001 - report, never traceback, to someone installing the product
        return False, f"could not prepare the database ({type(exc).__name__}: {str(exc)[:160]})"
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _ensure_admin(url: str, sqlite_path: str, username: str, password: str) -> tuple[bool, str, str | None]:
    from .security import MIN_PASSWORD_LENGTH, hash_password
    from .store import Store

    saved = os.environ.get("MUNSHI_DATABASE_URL")
    if url:
        os.environ["MUNSHI_DATABASE_URL"] = url
    try:
        store = Store(sqlite_path)
        try:
            if store.user_by_username(username):
                return True, f"operator account '{username}' already exists (left unchanged)", None
            generated = None
            if not password:
                password = generated = secrets.token_urlsafe(18)
            if len(password) < MIN_PASSWORD_LENGTH:
                return False, f"the password must be at least {MIN_PASSWORD_LENGTH} characters", None
            store.create_user(None, username, hash_password(password), "staff")
            return True, f"created operator account '{username}'", generated
        finally:
            store.close()
    finally:
        if saved is None:
            os.environ.pop("MUNSHI_DATABASE_URL", None)
        else:
            os.environ["MUNSHI_DATABASE_URL"] = saved


def write_env_file(path: str, values: dict[str, str]) -> tuple[list[str], list[str]]:
    """Add the given KEY=value lines to a configuration file. Existing keys are never changed. Returns (added, kept)."""
    target = Path(path)
    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    present = set(re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s*=", existing, re.MULTILINE))
    added, kept = [], []
    lines = []
    for key, value in values.items():
        if value == "":
            continue
        (kept if key in present else added).append(key)
        if key not in present:
            lines.append(f"{key}={value}")
    if lines:
        prefix = "" if not existing or existing.endswith("\n") else "\n"
        target.write_text(existing + prefix + "\n".join(lines) + "\n", encoding="utf-8")
        try:
            target.chmod(stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
    return added, kept


def run_setup(options: SetupOptions) -> SetupResult:
    result = SetupResult()
    if options.environment != "development" and Path(options.env_file).name == ".env":
        result.add("Configuration file", False, "a file called .env is refused outside development (secrets belong in the secret store or the container environment); use another name such as munshi.env")
        return result
    url = options.database_url.strip()
    if url:
        ok, detail = verify_postgres(url, create=options.create_database)
        result.add(f"PostgreSQL {_redact_url(url)}", ok, detail)
        if not ok:
            return result
    else:
        Path(options.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        result.add(f"SQLite file {options.sqlite_path}", True, "single-process mode; use PostgreSQL for more than one process")
    ok, detail = _apply_schema(url, options.sqlite_path)
    if not result.add("Database tables and migrations", ok, detail):
        return result
    ok, detail, generated = _ensure_admin(url, options.sqlite_path, options.admin_username, options.admin_password or os.environ.get("MUNSHI_STAFF_PASSWORD", ""))
    result.generated_password = generated
    if not result.add("Operator account", ok, detail):
        return result
    values = {"MUNSHI_ENV": options.environment, "MUNSHI_DATABASE_URL": url, "MUNSHI_DB_PATH": "" if url else options.sqlite_path, "MUNSHI_REDIS_URL": options.redis_url}
    values.update(options.extra)
    added, kept = write_env_file(options.env_file, values)
    secret_note = " It contains database credentials: keep it out of git (it is in .gitignore) and out of backups you share." if url else ""
    result.add(f"Configuration file {options.env_file}", True, (f"added {', '.join(added)}" if added else "nothing to add") + (f"; kept existing {', '.join(kept)}" if kept else "") + secret_note)
    return result


# ------------------------------------------------------------------ doctor
def _startup_step() -> Step:
    """Build the whole application, exactly as `serve` does, and throw it away without binding a port.

    This is the check that was missing. Every other check said the databases were fine, and the server still would
    not start, because an object the application asks for at construction time was not there -- LogStore had no
    add_columns_if_missing, and nothing exercised that path until systemd did. create_app() touches the stores, the
    telemetry tables, the key service, the assistant and every route, so a crash in any of them shows up here, on
    the operator's terminal, with the traceback, instead of in a restart loop."""
    from .app import Settings, create_app

    application = None
    try:
        application = create_app(Settings.from_env())
        routes = len(list(application.router.routes()))
        return Step("Application start-up", True, f"built without binding a port; {routes} routes")
    except Exception as exc:  # noqa: BLE001 - the whole point is to report it rather than die
        return Step("Application start-up", False, f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}")
    finally:
        # The stores opened by create_app are closed by its cleanup context, which never runs for an app that is
        # never served. Close what can be closed so doctor does not leave a pool or a writer thread behind.
        if application is not None:
            from .api import LOGS, STORE

            for key in (LOGS, STORE):          # the logs writer first: it flushes into the database the store owns
                closer = getattr(application.get(key), "close", None)
                if closer is not None:
                    try:
                        closer()
                    except Exception:  # noqa: BLE001
                        pass


def run_doctor(env=None) -> list[Step]:
    env = os.environ if env is None else env
    steps: list[Step] = []
    try:
        mode = environment()
        steps.append(Step("Environment", True, mode))
        if mode != "development" and Path(".env").exists():
            steps.append(Step(".env file", False, "present while MUNSHI_ENV is not development; secrets must come from the secret store"))
    except SecretsError as exc:
        steps.append(Step("Environment", False, str(exc)))
    from .db import oracle_configured

    if oracle_configured(env):
        from .db.oracle_setup import oracle_checks

        steps.extend(oracle_checks(env))
        steps.append(Step("Role", True, env.get("MUNSHI_ROLE", "").strip().lower() or "not set: MUNSHI_ROLE must be 'cloud' on the shared server"))
        return steps
    url = env.get("MUNSHI_DATABASE_URL", "").strip()
    if url:
        ok, detail = verify_postgres(url)
        steps.append(Step(f"PostgreSQL {_redact_url(url)}", ok, detail))
    else:
        path = env.get("MUNSHI_DB_PATH", "munshi-cloud.sqlite")
        steps.append(Step(f"SQLite file {path}", Path(path).exists(), "found" if Path(path).exists() else "not created yet: run setup"))
    if steps[-1].ok:
        from .store import MIGRATIONS, Store

        try:
            store = Store(env.get("MUNSHI_DB_PATH", "munshi-cloud.sqlite"))
            applied = {r["version"] for r in store._all("SELECT version FROM schema_migrations")}
            store.close()
            pending = sorted({v for v, _ in MIGRATIONS} - applied)
            steps.append(Step("Migrations", not pending, "all applied" if not pending else f"pending: {pending}"))
        except Exception as exc:  # noqa: BLE001
            steps.append(Step("Migrations", False, f"could not read: {type(exc).__name__}"))
    redis_url = env.get("MUNSHI_REDIS_URL", "").strip()
    if redis_url:
        try:
            import redis

            redis.Redis.from_url(redis_url, socket_connect_timeout=3).ping()
            steps.append(Step("Redis", True, "reachable"))
        except Exception as exc:  # noqa: BLE001
            steps.append(Step("Redis", False, f"not reachable ({type(exc).__name__})"))
    else:
        steps.append(Step("Redis", True, "not configured: rate limits and the shop relay stay in one process"))
    kms = env.get("MUNSHI_KMS", "").strip().lower() or ("local" if env.get("MUNSHI_ENV", "development") == "development" else "aws")
    steps.append(Step("Key service", True, kms))
    steps.append(_startup_step())
    from .aiconfig import PROVIDER_KEY_ENV

    keys = sorted(name for name in PROVIDER_KEY_ENV.values() if env.get(name))
    steps.append(Step("Provider keys present", bool(keys), ", ".join(keys) if keys else "none set: the assistant will answer only from the built-in catalogue"))
    steps.append(Step("Plugins", True, env.get("MUNSHI_PLUGINS", "").strip() or "none"))
    return steps
