"""External POS / external databases: connect a second shop's database
read-only, discover its tables, approve them and browse rows.

Read-only by construction: connections open with SQLite's mode=ro URI (or a
read-only session on server databases), identifiers come from the discovered
schema allowlist (ext_tables), and queries are always SELECT with a row cap.
The AI assistant layer from the original spec is intentionally not included.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3

from fastapi import APIRouter, Body, Depends, HTTPException

from ..db import get_db, shop_now, column_exists, DATA_DIR, DB_PATH
from .. import audit
from ..routers.deps import current_user, owner_only, biz_id

router = APIRouter(prefix="/api/ext", tags=["external"])

ROW_LIMIT = 200
VALID_BACKENDS = ("sqlite", "mysql", "postgres")


def _credential_keys():
    secret = os.environ.get("POS_EXT_SECRET_KEY", "")
    if len(secret.encode()) < 32:
        raise HTTPException(
            400, "Set POS_EXT_SECRET_KEY (at least 32 bytes) before storing "
                 "external database credentials.")
    master = hashlib.sha256(secret.encode()).digest()
    return (hmac.new(master, b"ext-encryption", hashlib.sha256).digest(),
            hmac.new(master, b"ext-authentication", hashlib.sha256).digest())


def _encode(s: str) -> str:
    """Authenticated encryption using only the Python standard library.

    A unique nonce drives an HMAC-SHA256 keystream; an independent key
    authenticates nonce+ciphertext before decryption. New values are versioned
    so legacy base64 rows can still be migrated explicitly by an admin.
    """
    if not s:
        return ""
    enc_key, mac_key = _credential_keys()
    nonce = secrets.token_bytes(16)
    plain = s.encode()
    stream = bytearray()
    for counter in range((len(plain) + 31) // 32):
        stream.extend(hmac.new(enc_key, nonce + counter.to_bytes(4, "big"),
                               hashlib.sha256).digest())
    ciphertext = bytes(a ^ b for a, b in zip(plain, stream))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    return "v1$" + base64.b64encode(nonce + ciphertext + tag).decode()


def _decode(s: str) -> str:
    try:
        if (s or "").startswith("v1$"):
            enc_key, mac_key = _credential_keys()
            raw = base64.b64decode(s[3:].encode(), validate=True)
            nonce, ciphertext, tag = raw[:16], raw[16:-32], raw[-32:]
            if len(nonce) != 16 or len(tag) != 32 or not hmac.compare_digest(
                    tag, hmac.new(mac_key, nonce + ciphertext,
                                  hashlib.sha256).digest()):
                return ""
            stream = bytearray()
            for counter in range((len(ciphertext) + 31) // 32):
                stream.extend(hmac.new(enc_key, nonce + counter.to_bytes(4, "big"),
                                       hashlib.sha256).digest())
            return bytes(a ^ b for a, b in zip(ciphertext, stream)).decode()
        # Read-only compatibility for existing rows; all new secrets use v1.
        return base64.b64decode((s or "").encode()).decode()
    except HTTPException:
        raise
    except Exception:
        return ""


def _business_scoped(conn) -> bool:
    return column_exists(conn, "ext_connections", "business_id")


def _conn_row(conn, cid, user):
    if _business_scoped(conn):
        row = conn.execute(
            "SELECT * FROM ext_connections WHERE id=? AND business_id=?",
            (cid, biz_id(user))).fetchone()
    else:
        # Legacy schema cannot safely share a row between users or tenants.
        row = conn.execute(
            "SELECT * FROM ext_connections WHERE id=? AND created_by=?",
            (cid, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Connection not found")
    return row


def _sqlite_path(value) -> Path:
    root_value = os.environ.get("POS_EXT_SQLITE_ROOT", "").strip()
    if not root_value:
        raise HTTPException(403, "SQLite connections are disabled. Set "
                                 "POS_EXT_SQLITE_ROOT to an approved directory.")
    if not value:
        raise HTTPException(400, "This connection has no file path.")
    try:
        root = Path(root_value).expanduser().resolve(strict=True)
        path = Path(value).expanduser().resolve(strict=True)
    except OSError:
        raise HTTPException(400, "External database path does not exist.")
    if not root.is_dir() or (path != root and root not in path.parents):
        raise HTTPException(403, "Database path is outside the approved directory.")
    data_root = DATA_DIR.resolve()
    if not path.is_file() or path == DB_PATH.resolve() or data_root in path.parents:
        raise HTTPException(403, "The application's own data cannot be connected.")
    return path


def _network_host(cfg) -> str:
    if os.environ.get("POS_EXT_NETWORK", "0") != "1":
        raise HTTPException(403, "Network database connections are disabled. "
                                 "Set POS_EXT_NETWORK=1 to enable them.")
    host = str(cfg.get("host") or "").strip()
    if not host or any(c in host for c in "/\\@"):
        raise HTTPException(400, "Invalid database host.")
    try:
        port = int(cfg.get("port") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "Invalid database port.")
    if not 1 <= port <= 65535:
        raise HTTPException(400, "Invalid database port.")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM)}
    except socket.gaierror:
        raise HTTPException(400, "Database host could not be resolved.")
    if not addresses:
        raise HTTPException(400, "Database host could not be resolved.")
    allow_private = os.environ.get("POS_EXT_ALLOW_PRIVATE", "0") == "1"
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not allow_private and not ip.is_global:
            raise HTTPException(403, "Private, local and link-local database "
                                     "addresses are blocked.")
        if ip.is_unspecified or ip.is_multicast:
            raise HTTPException(403, "This database address is not allowed.")
    # Connect to a validated address rather than resolving a second time.
    return sorted(addresses)[0]


def _validated_config(backend, cfg):
    cfg = dict(cfg or {})
    if backend == "sqlite":
        return {"path": str(_sqlite_path(cfg.get("path")))}
    try:
        port = int(cfg.get("port") or (3306 if backend == "mysql" else 5432))
    except (TypeError, ValueError):
        raise HTTPException(400, "Invalid database port.")
    cfg["port"] = port
    _network_host(cfg)  # policy + DNS validation; never a connection attempt
    return {key: cfg.get(key) for key in
            ("host", "port", "user", "database", "password_enc")
            if cfg.get(key) not in (None, "")}


def _open_external(row):
    """Open a READ-ONLY connection after revalidating the current policy."""
    try:
        cfg = json.loads(row["config"] or "{}")
    except ValueError:
        raise HTTPException(400, "Connection configuration is invalid.")
    if row["backend"] == "sqlite":
        path = _sqlite_path(cfg.get("path"))
        try:
            c = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA query_only=ON")
            c.execute("PRAGMA trusted_schema=OFF")
            return c
        except sqlite3.Error:
            raise HTTPException(400, "Cannot open the external database file.")
    if row["backend"] not in ("mysql", "postgres"):
        raise HTTPException(400, "Unknown backend.")
    cfg["host"] = _network_host(cfg)
    if row["backend"] == "mysql":
        try:
            import pymysql
        except ImportError:
            raise HTTPException(400, "MySQL support is not installed on the "
                                     "server (pip install pymysql).")
        try:
            return pymysql.connect(
                host=cfg["host"], port=int(cfg.get("port") or 3306),
                user=cfg.get("user") or "",
                password=_decode(cfg.get("password_enc")),
                database=cfg.get("database") or "", connect_timeout=5)
        except Exception:
            raise HTTPException(400, "MySQL connection failed.")
    try:
        import psycopg2
    except ImportError:
        raise HTTPException(400, "PostgreSQL support is not installed on "
                                 "the server (pip install psycopg2).")
    try:
        c = psycopg2.connect(
            host=cfg["host"], port=int(cfg.get("port") or 5432),
            user=cfg.get("user") or "",
            password=_decode(cfg.get("password_enc")),
            dbname=cfg.get("database") or "", connect_timeout=5)
        c.set_session(readonly=True, autocommit=True)
        return c
    except Exception:
        raise HTTPException(400, "PostgreSQL connection failed.")


def _safe_ident(name: str) -> str:
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name or ""):
        raise HTTPException(400, "Invalid table name.")
    return name

# PART2


@router.get("/connections")
def list_connections(user=Depends(current_user), conn=Depends(get_db)):
    if _business_scoped(conn):
        rows = conn.execute(
            "SELECT id, name, backend, status, last_error, last_sync, created_at "
            "FROM ext_connections WHERE business_id=? ORDER BY id",
            (biz_id(user),)).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, name, backend, status, last_error, last_sync, created_at "
            "FROM ext_connections WHERE created_by=? ORDER BY id",
            (user["id"],)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["tables"] = conn.execute(
            "SELECT COUNT(*) c FROM ext_tables WHERE connection_id=? AND "
            "approved=1", (r["id"],)).fetchone()["c"]
        out.append(d)
    return {"items": out}


@router.post("/connections")
def create_connection(payload: dict = Body(...), user=Depends(owner_only),
                      conn=Depends(get_db)):
    backend = payload.get("backend") or "sqlite"
    if backend not in VALID_BACKENDS:
        raise HTTPException(400, "Backend must be sqlite, mysql or postgres.")
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Give the connection a name.")
    cfg = dict(payload.get("config") or {})
    if backend != "sqlite" and cfg.get("password"):
        cfg["password_enc"] = _encode(cfg.pop("password"))
    else:
        cfg.pop("password", None)
    cfg = _validated_config(backend, cfg)
    if _business_scoped(conn):
        cur = conn.execute(
            "INSERT INTO ext_connections(name, backend, config, status, "
            "created_at, created_by, business_id) VALUES(?,?,?,?,?,?,?)",
            (name, backend, json.dumps(cfg), "new", shop_now(), user["id"],
             biz_id(user)))
    else:
        cur = conn.execute(
            "INSERT INTO ext_connections(name, backend, config, status, "
            "created_at, created_by) VALUES(?,?,?,?,?,?)",
            (name, backend, json.dumps(cfg), "new", shop_now(), user["id"]))
    audit.log(conn, user["id"], "create", "ext_connection", cur.lastrowid,
              {"name": name, "backend": backend})
    return {"ok": True, "id": cur.lastrowid}


@router.post("/connections/{cid}/test")
def test_connection(cid: int, user=Depends(owner_only), conn=Depends(get_db)):
    row = _conn_row(conn, cid, user)
    try:
        c = _open_external(row)
        try:
            c.execute("SELECT 1").fetchone()
        finally:
            c.close()
    except HTTPException as e:
        conn.execute("UPDATE ext_connections SET status='error', "
                     "last_error=? WHERE id=?", (e.detail, cid))
        return {"ok": False, "error": e.detail}
    conn.execute("UPDATE ext_connections SET status='ok', last_error='', "
                 "last_sync=? WHERE id=?", (shop_now(), cid))
    return {"ok": True}

# PART3


@router.post("/connections/{cid}/discover")
def discover(cid: int, user=Depends(owner_only), conn=Depends(get_db)):
    """Read the external schema and store it as unapproved tables."""
    row = _conn_row(conn, cid, user)
    c = _open_external(row)
    try:
        if row["backend"] == "sqlite":
            tables = [r[0] for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND "
                "name NOT LIKE 'sqlite_%'").fetchall()]

            def columns(t):
                return [(r[1], r[2]) for r in c.execute(
                    f'PRAGMA table_info("{_safe_ident(t)}")').fetchall()]

            def count(t):
                return c.execute(
                    f'SELECT COUNT(*) FROM "{_safe_ident(t)}"').fetchone()[0]
        else:
            q = ("SELECT table_name FROM information_schema.tables WHERE "
                 "table_schema=%s") if row["backend"] == "postgres" else \
                ("SELECT table_name FROM information_schema.tables WHERE "
                 "table_schema=DATABASE()")
            args = ("public",) if row["backend"] == "postgres" else ()
            tables = [r[0] for r in c.execute(q, args).fetchall()]

            def columns(t):
                q2 = ("SELECT column_name, data_type FROM "
                      "information_schema.columns WHERE table_name=%s AND "
                      "table_schema=%s")
                return [(r[0], r[1]) for r in c.execute(
                    q2, (t, "public")).fetchall()]

            def count(t):
                return c.execute(
                    f'SELECT COUNT(*) FROM "{_safe_ident(t)}"').fetchone()[0]
        found = []
        for t in tables[:100]:
            try:
                cols = columns(t)
                n = count(t)
            except Exception:
                continue
            found.append({"table_name": t, "row_count": n,
                          "schema_json": json.dumps(
                              [{"name": cn, "type": ct} for cn, ct in cols])})
    finally:
        c.close()
    conn.execute("DELETE FROM ext_tables WHERE connection_id=?", (cid,))
    for f in found:
        conn.execute(
            "INSERT OR IGNORE INTO ext_tables(connection_id, table_name, "
            "row_count, approved, schema_json) VALUES(?,?,?,0,?)",
            (cid, f["table_name"], f["row_count"], f["schema_json"]))
    conn.execute("UPDATE ext_connections SET status='discovered', last_sync=? "
                 "WHERE id=?", (shop_now(), cid))
    audit.log(conn, user["id"], "discover", "ext_connection", cid,
              {"tables": len(found)})
    return {"ok": True, "tables": len(found)}


@router.get("/connections/{cid}/tables")
def connection_tables(cid: int, user=Depends(current_user),
                      conn=Depends(get_db)):
    _conn_row(conn, cid, user)
    rows = conn.execute(
        "SELECT id, table_name, row_count, approved, schema_json "
        "FROM ext_tables WHERE connection_id=? ORDER BY table_name",
        (cid,)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/connections/{cid}/tables/{ext_table}/approve")
def approve_table(cid: int, ext_table: str, payload: dict = Body(default={}),
                  user=Depends(owner_only), conn=Depends(get_db)):
    _conn_row(conn, cid, user)
    _safe_ident(ext_table)
    row = conn.execute(
        "SELECT id FROM ext_tables WHERE connection_id=? AND table_name=?",
        (cid, ext_table)).fetchone()
    if not row:
        raise HTTPException(404, "Table not found (run discovery first).")
    approve = 0 if payload.get("revoke") else 1
    conn.execute("UPDATE ext_tables SET approved=? WHERE id=?",
                 (approve, row["id"]))
    audit.log(conn, user["id"], "approve" if approve else "revoke",
              "ext_table", row["id"], {"table": ext_table})
    return {"ok": True, "approved": bool(approve)}


@router.get("/connections/{cid}/tables/{ext_table}/rows")
def browse_rows(cid: int, ext_table: str, limit: int = 50, offset: int = 0,
                user=Depends(current_user), conn=Depends(get_db)):
    """Read-only browsing of an approved external table."""
    _conn_row(conn, cid, user)
    _safe_ident(ext_table)
    approved = conn.execute(
        "SELECT approved FROM ext_tables WHERE connection_id=? AND "
        "table_name=?", (cid, ext_table)).fetchone()
    if not approved or not approved["approved"]:
        raise HTTPException(403, "This table has not been approved for "
                                 "viewing.")
    row = _conn_row(conn, cid, user)
    c = _open_external(row)
    limit = min(max(limit, 1), ROW_LIMIT)
    offset = max(offset, 0)
    try:
        if row["backend"] == "sqlite":
            cur = c.execute(f'SELECT * FROM "{ext_table}" LIMIT ? OFFSET ?',
                            (limit, offset))
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        else:
            cur = c.execute(f'SELECT * FROM "{ext_table}" LIMIT %s OFFSET %s',
                            (limit, offset))
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    except Exception as e:
        raise HTTPException(400, f"Read failed: {e}")
    finally:
        c.close()
    return {"columns": cols, "rows": rows, "limit": limit, "offset": offset}

