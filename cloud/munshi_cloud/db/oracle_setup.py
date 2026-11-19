"""Create and migrate the two Oracle databases. Run by hand, never by a running server.

    python -m munshi_cloud db-setup  --target core     (prompts for the ADMIN password, then the application password)
    python -m munshi_cloud db-setup  --target logs
    python -m munshi_cloud db-migrate --target core    (applies any DDL file newer than the recorded version)

How the privileges are arranged, and why.

  * The SCHEMA OWNER (MUNSHI_CORE, MUNSHI_LOGS) owns every table. It is created with NO AUTHENTICATION, so there is
    no password to leak and nothing can log in as it. Its objects are created by ADMIN with CURRENT_SCHEMA pointed
    at it, during setup only.
  * The APPLICATION USER (MUNSHI_APP) has CREATE SESSION and object privileges on those tables, and nothing else:
    no DDL, no quota, no ability to create or drop anything. Its sessions resolve unqualified names in the owner's
    schema, which is why the application's SQL needs no schema prefix.
  * ADMIN is used here and nowhere else. The password is read with getpass: never from the environment, never from
    a file, never from the command line, and it is not kept after the connection is opened.
  * audit_log and dev_audit get INSERT and SELECT only, so the request path cannot rewrite its own history. The
    database triggers refuse an UPDATE or DELETE as well; the missing grant means it never reaches them.

Nothing in this module prints a password, a DSN or a wallet path's contents.
"""

from __future__ import annotations

import getpass
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .oracle import OracleConfigError, check_wallet, oracle_settings

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
DEFAULT_OWNER = {"core": "MUNSHI_CORE", "logs": "MUNSHI_LOGS"}

APPEND_ONLY = {"audit_log", "dev_audit"}            # evidence: insert and read, never change
LOGS_UPDATABLE = {"ai_requests"}                    # one column (feedback) is set after the fact

# Oracle's "that already exists" family, and nothing else. Re-running setup must be boring, not an error.
#   955 name is already used by an existing object      1408 such column list already indexed
#  1430 column being added already exists               1442 column already NOT NULL
#  1451 column already NULL                             1920 user name conflicts with another user or role
#  2260 table can have only one primary key             2261 such unique or primary key already exists
#  2264 name already used by an existing constraint
ALREADY_THERE = (955, 1408, 1430, 1442, 1451, 1920, 2260, 2261, 2264)

# ORA-28007 "the password cannot be reused" is the password policy refusing to set the password the user already
# has. For setup that is not a failure: it means the settings file and the database already agree, which is the
# state setup is trying to reach.
PASSWORD_ALREADY_SET = 28007


class SetupError(RuntimeError):
    """Something the operator must fix. The message never contains a secret."""


@dataclass
class Step:
    name: str
    ok: bool
    detail: str


# ---------------------------------------------------------------------------- the DDL files
def sql_files(target: str) -> list[tuple[int, Path]]:
    """Every versioned DDL file for one database, oldest first. The number in the filename is the version."""
    directory = SQL_DIR / target
    if not directory.is_dir():
        raise SetupError(f"No DDL for target '{target}': {directory} does not exist.")
    out = []
    for path in sorted(directory.glob("*.sql")):
        match = re.match(r"(\d+)_", path.name)
        if not match:
            raise SetupError(f"{path.name} does not start with a version number (for example 002_devices.sql).")
        out.append((int(match.group(1)), path))
    if not out:
        raise SetupError(f"No .sql files in {directory}.")
    return out


def statements(text: str) -> list[str]:
    """Split a DDL file into statements. A PL/SQL block (trigger) ends at `END;`, not at the first semicolon."""
    out: list[str] = []
    current = ""
    depth = 0
    for line in text.splitlines():
        bare = line.strip()
        if bare.startswith("--") or not bare:
            continue
        current += ("\n" if current else "") + line
        upper = bare.upper()
        depth += len(re.findall(r"\bBEGIN\b", upper)) - len(re.findall(r"\bEND\b", upper))
        depth = max(0, depth)
        if bare.endswith(";") and depth == 0:
            out.append(current.rstrip().rstrip(";") if not re.search(r"\bEND\s*;?$", bare, re.IGNORECASE) else current.rstrip())
            current = ""
    if current.strip():
        out.append(current.strip())
    return out


# ---------------------------------------------------------------------------- running them
def error_code(exc) -> int | None:
    """The ORA- number, or None when this is not an Oracle error."""
    error = getattr(exc, "args", [None])[0]
    code = getattr(error, "code", None)
    return code if isinstance(code, int) else None


def _is_already_there(exc) -> bool:
    return error_code(exc) in ALREADY_THERE


def _run(cursor, sql: str, *, tolerate_existing: bool = True) -> str:
    try:
        cursor.execute(sql)
        return "done"
    except Exception as exc:  # noqa: BLE001 - re-raised below unless it means "already there"
        if tolerate_existing and _is_already_there(exc):
            return "already there"
        raise


def _connect_admin(settings: dict, password: str):
    try:
        import oracledb
    except ImportError as exc:
        raise SetupError("db-setup needs the oracledb package: pip install 'munshi-cloud[oracle]'.") from exc
    missing = check_wallet(settings["wallet_dir"])
    if missing:
        raise SetupError(f"The wallet folder is incomplete: missing {', '.join(missing)}.")
    try:
        return oracledb.connect(
            user="ADMIN", password=password, dsn=settings["dsn"],
            config_dir=str(settings["wallet_dir"]), wallet_location=str(settings["wallet_dir"]),
            wallet_password=settings["wallet_password"],
        )
    except Exception as exc:  # noqa: BLE001
        raise SetupError(f"Could not connect as ADMIN to the {settings['dsn']} service: {_safe(exc)}") from exc


def _safe(exc: BaseException) -> str:
    """An Oracle error without the connect string, which can carry the wallet path and the user name."""
    text = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    return re.sub(r"(?i)(password|wallet_password)\s*=\s*\S+", r"\1=<redacted>", text)[:300]


def _create_app_user(cursor, app_user: str, password: str) -> str:
    """CREATE USER takes no bind variable for the password, so it goes into the statement text -- and the statement
    text therefore never reaches a message, a log or an exception. Re-running with a new password updates it."""
    if '"' in password or "\n" in password:
        raise SetupError("The application password must not contain a double quote or a newline; choose another one.")
    try:
        cursor.execute(f'CREATE USER {app_user} IDENTIFIED BY "{password}"')
        return "created"
    except Exception as exc:  # noqa: BLE001
        if not _is_already_there(exc):
            raise SetupError(f"Could not create {app_user}: {_safe(exc)}") from None
    try:
        cursor.execute(f'ALTER USER {app_user} IDENTIFIED BY "{password}"')
        return "already there, password set to match the settings file"
    except Exception as exc:  # noqa: BLE001
        if error_code(exc) == PASSWORD_ALREADY_SET:
            # The policy will not let this password be set again, because it is already the one in use.
            # Nothing to do, and nothing wrong.
            return "already there, password already matches the settings file"
        raise SetupError(f"Could not set the password for {app_user}: {_safe(exc)}") from None


def table_names(target: str) -> list[str]:
    """The tables the DDL creates, read from the files so the grants can never fall behind the schema."""
    found: list[str] = []
    for _, path in sql_files(target):
        for statement in statements(path.read_text(encoding="utf-8")):
            match = re.match(r"\s*CREATE\s+TABLE\s+(\w+)", statement, re.IGNORECASE)
            if match and match.group(1).lower() != "schema_migrations":
                found.append(match.group(1).lower())
    return found


def grant_statements(target: str, owner: str, app_user: str) -> list[str]:
    """One GRANT per table, narrowest that still lets the application work. See the module docstring."""
    out = [f"GRANT CREATE SESSION TO {app_user}"]
    for table in table_names(target):
        if table in APPEND_ONLY:
            rights = "SELECT, INSERT"
        elif target == "logs":
            rights = "SELECT, INSERT, DELETE" + (", UPDATE" if table in LOGS_UPDATABLE else "")
        else:
            rights = "SELECT, INSERT, UPDATE, DELETE"
        out.append(f"GRANT {rights} ON {owner}.{table} TO {app_user}")
    out.append(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {owner}.schema_migrations TO {app_user}")
    return out


def _apply_grants(cursor, target: str, owner: str, app_user: str) -> Step:
    """Grant the application user its rights on every table the DDL files create. Safe to repeat: GRANT on an existing grant is
    a no-op. A grant on a table the DDL could not create will be refused too; report them together rather than stopping, so one
    run tells the operator everything that is wrong."""
    refused = []
    for sql in grant_statements(target, owner, app_user):
        try:
            _run(cursor, sql)
        except Exception as exc:  # noqa: BLE001
            code = error_code(exc)
            what = sql.split(" ON ")[-1].split(" TO ")[0] if " ON " in sql else sql
            refused.append(f"{what} (ORA-{code:05d})" if code else what)
    if refused:
        return Step("Privileges", False, f"{len(refused)} grant(s) refused: " + ", ".join(refused[:6]) + (" ..." if len(refused) > 6 else ""))
    return Step("Privileges", True, f"{app_user} has CREATE SESSION and data rights only; no DDL, no quota")


# ---------------------------------------------------------------------------- the commands
def run_setup(target: str, env=None, *, owner: str | None = None, ask=getpass.getpass) -> list[Step]:
    """Create the schema owner, the application user, the tables and the grants. Safe to run again."""
    if target not in DEFAULT_OWNER:
        raise SetupError(f"--target must be 'core' or 'logs', not '{target}'.")
    try:
        settings = oracle_settings(target, env)
    except OracleConfigError as exc:
        raise SetupError(str(exc)) from exc
    owner = (owner or DEFAULT_OWNER[target]).upper()
    app_user = settings["user"].upper()
    if app_user in {"ADMIN", "SYS", "SYSTEM", owner}:
        raise SetupError(f"MUNSHI_ORACLE_{target.upper()}_USER must be a separate application user, not ADMIN and not the schema owner {owner}.")

    admin_password = ask(f"Oracle ADMIN password for the {target} database (not shown, not stored): ")
    if not admin_password:
        raise SetupError("No ADMIN password given; nothing was changed.")

    steps: list[Step] = []
    connection = _connect_admin(settings, admin_password)
    del admin_password
    try:
        cursor = connection.cursor()
        steps.append(Step("Connected as ADMIN", True, f"service {settings['dsn']}"))

        steps.append(Step(f"Schema owner {owner}", True, _run(cursor, f"CREATE USER {owner} NO AUTHENTICATION")))
        _run(cursor, f"ALTER USER {owner} QUOTA UNLIMITED ON DATA")
        steps.append(Step(f"Application user {app_user}", True, _create_app_user(cursor, app_user, settings["password"])))
        _run(cursor, f"ALTER USER {app_user} QUOTA 0 ON DATA")      # it owns nothing, so it needs no space of its own

        cursor.execute(f"ALTER SESSION SET CURRENT_SCHEMA = {owner}")
        applied, pending = _apply(cursor, target, steps)
        schema_ok = all(step.ok for step in steps)
        steps.append(Step("Schema", schema_ok, f"version {applied}" + (f", applied {pending}" if pending else ", already current")))

        steps.append(_apply_grants(cursor, target, owner, app_user))

        cursor.execute(f"ALTER USER {app_user} DEFAULT TABLESPACE DATA")
        connection.commit()
    except SetupError:
        raise
    except Exception as exc:  # noqa: BLE001
        steps.append(Step("Setup", False, _safe(exc)))
        return steps
    finally:
        connection.close()
    return steps


def run_migrate(target: str, env=None, *, owner: str | None = None, ask=getpass.getpass) -> list[Step]:
    """Apply any DDL file newer than the version recorded in this database, then re-grant the application user its rights.

    The grants matter: a table created by a migration is owned by the schema owner, and the application user can touch nothing
    that was not granted to it, so without this a new table would exist and the first insert into it would fail with ORA-00942.
    db-setup grants after its DDL for the same reason; a migration that adds a table needs the same step. It creates no user."""
    try:
        settings = oracle_settings(target, env)
    except OracleConfigError as exc:
        raise SetupError(str(exc)) from exc
    owner = (owner or DEFAULT_OWNER[target]).upper()
    app_user = settings["user"].upper()
    if app_user in {"ADMIN", "SYS", "SYSTEM", owner}:
        raise SetupError(f"MUNSHI_ORACLE_{target.upper()}_USER must be a separate application user, not ADMIN and not the schema owner {owner}.")
    admin_password = ask(f"Oracle ADMIN password for the {target} database (not shown, not stored): ")
    if not admin_password:
        raise SetupError("No ADMIN password given; nothing was changed.")
    steps: list[Step] = []
    connection = _connect_admin(settings, admin_password)
    del admin_password
    try:
        cursor = connection.cursor()
        cursor.execute(f"ALTER SESSION SET CURRENT_SCHEMA = {owner}")
        applied, pending = _apply(cursor, target, steps)
        steps.append(Step("Schema", all(step.ok for step in steps), f"version {applied}" + (f", applied {pending}" if pending else ", nothing to do")))
        steps.append(_apply_grants(cursor, target, owner, app_user))
        connection.commit()
    except Exception as exc:  # noqa: BLE001
        steps.append(Step("Migrate", False, _safe(exc)))
    finally:
        connection.close()
    return steps


def oracle_checks(env=None) -> list[Step]:
    """What `doctor` reports for Oracle: a real connection to each database, as the application user, and the
    privileges the running server actually needs. No value from the environment is printed."""
    from .oracle import OracleDatabase

    steps: list[Step] = []
    for target in ("core", "logs"):
        label = f"Oracle {target}"
        try:
            settings = oracle_settings(target, env)
        except OracleConfigError as exc:
            steps.append(Step(label, False, str(exc)))
            continue
        missing = check_wallet(settings["wallet_dir"])
        steps.append(Step(f"{label} wallet", not missing, "tnsnames.ora and ewallet.pem present" if not missing else f"missing {', '.join(missing)}"))
        if missing:
            continue
        database = None
        try:
            database = OracleDatabase(target, env)
            database.ping()
            user = database.connected_user().upper()
            steps.append(Step(f"{label} connection", user not in {"ADMIN", "SYS", "SYSTEM"},
                              f"SELECT 1 FROM dual answered; connected as {user}, schema {settings['schema']}"
                              + ("" if user not in {"ADMIN", "SYS", "SYSTEM"} else " -- this must NOT be an administrator")))
            steps.append(Step(f"{label} pool", True, f"open, {settings['pool_min']}-{settings['pool_max']} sessions"))

            version = database.one("SELECT MAX(version) AS v FROM schema_migrations")
            expected = max(v for v, _ in sql_files(target))
            current = (version or {}).get("v") or 0
            steps.append(Step(f"{label} schema version", current == expected, f"{current} in the database, {expected} in munshi_cloud/sql/{target}"))

            wanted = table_names(target)
            present = {row["table_name"].lower() for row in database.all(
                "SELECT table_name FROM all_tables WHERE owner = :1", [settings["schema"]])}
            absent = [name for name in wanted if name not in present]
            steps.append(Step(f"{label} tables", not absent, f"all {len(wanted)} present" if not absent else f"missing: {', '.join(absent[:8])}"))

            if target == "logs":
                rights = {row["privilege"] for row in database.all(
                    "SELECT privilege FROM all_tab_privs WHERE table_schema = :1 AND table_name = 'AI_REQUESTS' AND grantee = USER",
                    [settings["schema"]])}
                steps.append(Step(f"{label} insert grant", "INSERT" in rights, ", ".join(sorted(rights)) or "none: usage logging would be dropped"))
        except Exception as exc:  # noqa: BLE001
            steps.append(Step(label, False, _safe(exc)))
        finally:
            if database is not None:
                database.close()
    return steps


def _first_words(statement: str) -> str:
    """Enough of a statement to recognise it in a report, with no values in it."""
    words = re.sub(r"\s+", " ", statement).split("(")[0].strip()
    return words[:70] + ("..." if len(re.sub(r"\s+", " ", statement)) > len(words) else "")


def _apply(cursor, target: str, steps: list[Step]) -> tuple[int, list[int]]:
    """Run every DDL file this database has not recorded.

    It does NOT stop at the first rejected statement. Oracle reports one problem at a time and a schema has many
    statements, so stopping would mean one trip to the VM per mistake. Every statement is attempted; every failure
    becomes its own step naming the file, the ORA- number and the statement it was on; and the version is written to
    schema_migrations only when the whole file went in. A re-run then retries that file from the top, which is safe
    because "already exists" is tolerated.

    Returns (highest recorded version, versions applied now)."""
    _run(cursor, "CREATE TABLE schema_migrations (version NUMBER(19) PRIMARY KEY, applied_at BINARY_DOUBLE NOT NULL)")
    cursor.execute("SELECT version FROM schema_migrations")
    done = {int(row[0]) for row in cursor.fetchall()}
    applied: list[int] = []
    for version, path in sql_files(target):
        if version in done:
            continue
        failures = 0
        for statement in statements(path.read_text(encoding="utf-8")):
            try:
                _run(cursor, statement)
            except Exception as exc:  # noqa: BLE001 - collected and reported together, not raised
                failures += 1
                code = error_code(exc)
                steps.append(Step(f"{path.name}: {_first_words(statement)}", False,
                                  f"ORA-{code:05d} {_safe(exc)}" if code else _safe(exc)))
        if failures:
            steps.append(Step(f"DDL {path.name}", False,
                              f"{failures} statement(s) rejected; version {version} NOT recorded, so a re-run retries the file"))
            continue
        cursor.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (:1, :2)", [version, time.time()])
        applied.append(version)
        steps.append(Step(f"DDL {path.name}", True, "applied"))
    highest = max(done | set(applied), default=0)
    return highest, applied
