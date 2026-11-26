"""Standalone security/recovery regression tests; uses only temporary state."""
import asyncio
import atexit
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock
import zipfile

# Import-time DB paths must never point at a developer's live data directory.
_TEST_ROOT = tempfile.TemporaryDirectory(prefix="universapos-security-tests-")
atexit.register(_TEST_ROOT.cleanup)
os.environ["POS_DATA_DIR"] = _TEST_ROOT.name
os.environ["POS_DB"] = "sqlite"

from fastapi import HTTPException, Response

from app.routers import auth, backup, expenses, ext, misc, uploads
from app.routers import deps


SCHEMA = """
CREATE TABLE roles(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE users(
 id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT, display_name TEXT,
 role_id INTEGER, is_active INTEGER DEFAULT 1, business_id INTEGER,
 created_at TEXT);
CREATE TABLE sessions(token TEXT, user_id INTEGER, created_at TEXT, expires_at TEXT);
CREATE TABLE audit_log(
 id INTEGER PRIMARY KEY, user_id INTEGER, action TEXT, entity TEXT,
 entity_id INTEGER, details TEXT, created_at TEXT);
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE backups(
 id INTEGER PRIMARY KEY, filename TEXT, kind TEXT, note TEXT, created_at TEXT);
CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE ext_connections(
 id INTEGER PRIMARY KEY, name TEXT, backend TEXT, config TEXT, status TEXT,
 last_error TEXT, last_sync TEXT, created_at TEXT, created_by INTEGER);
CREATE TABLE ext_tables(
 id INTEGER PRIMARY KEY, connection_id INTEGER, table_name TEXT,
 row_count INTEGER, approved INTEGER, schema_json TEXT);
"""


def database(schema=SCHEMA):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(schema)
    return conn


def file_database(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE backups(
         id INTEGER PRIMARY KEY, filename TEXT, kind TEXT, note TEXT,
         created_at TEXT);
        INSERT INTO users VALUES(1, 'before');
        INSERT INTO products VALUES(1, 'product');
    """)
    conn.commit()
    return conn


def owner_scope(role="owner"):
    return mock.patch.multiple(
        deps, role_of=mock.DEFAULT, create=True,
        **{"role_of.return_value": role})


class FakeUpload:
    def __init__(self, filename, data):
        self.filename = filename
        self.stream = io.BytesIO(data)
        self.closed = False

    async def read(self, size=-1):
        return self.stream.read(size)

    async def close(self):
        self.closed = True


class UserSecurityTests(unittest.TestCase):
    def setUp(self):
        self.conn = database()
        self.conn.executemany(
            "INSERT INTO roles VALUES(?,?)",
            [(1, "owner"), (2, "cashier"), (3, "superadmin")])
        self.conn.executemany(
            "INSERT INTO users VALUES(?,?,?,?,?,1,?,?)",
            [(1, "owner", "x", "Owner", 1, 2, "now"),
             (2, "staff", "old", "Staff", 2, 2, "now"),
             (3, "other", "secret", "Other", 2, 3, "now"),
             (4, "root", "root", "Root", 3, 2, "now")])
        self.owner = {"id": 1, "business_id": 2, "role_id": 1}

    def tearDown(self):
        self.conn.close()

    def test_owner_cannot_create_superadmin(self):
        with mock.patch.object(expenses, "role_of", return_value="owner"), \
                mock.patch.object(deps, "role_of", return_value="owner"):
            with self.assertRaises(HTTPException) as caught:
                expenses.create_user(
                    {"username": "bad", "password": "long-enough",
                     "role": "superadmin"}, self.owner, self.conn)
        self.assertEqual(caught.exception.status_code, 403)

    def test_user_target_is_tenant_scoped(self):
        with mock.patch.object(expenses, "role_of", return_value="owner"), \
                mock.patch.object(deps, "role_of", return_value="owner"):
            with self.assertRaises(HTTPException) as caught:
                expenses.update_user(3, {"display_name": "compromised"},
                                     self.owner, self.conn)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(self.conn.execute(
            "SELECT display_name FROM users WHERE id=3").fetchone()[0], "Other")

    def test_owner_cannot_modify_or_assign_superadmin(self):
        with mock.patch.object(expenses, "role_of", return_value="owner"), \
                mock.patch.object(deps, "role_of", return_value="owner"):
            for user_id, payload in ((4, {"is_active": False}),
                                     (2, {"role": "superadmin"})):
                with self.assertRaises(HTTPException) as caught:
                    expenses.update_user(user_id, payload, self.owner, self.conn)
                self.assertEqual(caught.exception.status_code, 403)

    def test_password_change_revokes_sessions_without_logging_password(self):
        self.conn.execute("INSERT INTO sessions VALUES('live',2,'now','later')")
        with mock.patch.object(expenses, "role_of", return_value="owner"), \
                mock.patch.object(deps, "role_of", return_value="owner"):
            expenses.update_user(2, {"password": "replacement-password"},
                                 self.owner, self.conn)
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM sessions WHERE user_id=2").fetchone())
        details = self.conn.execute(
            "SELECT details FROM audit_log WHERE entity='user'").fetchone()[0]
        self.assertNotIn("replacement-password", details)
        self.assertNotEqual(self.conn.execute(
            "SELECT password_hash FROM users WHERE id=2").fetchone()[0], "old")


class SettingsAndAuditTests(unittest.TestCase):
    def setUp(self):
        self.conn = database()
        self.conn.executemany(
            "INSERT INTO users VALUES(?,?,?,?,?,1,?,?)",
            [(1, "owner", "x", "Owner", 1, 2, "now"),
             (2, "other", "x", "Other", 1, 3, "now")])
        self.conn.executemany("INSERT INTO settings VALUES(?,?)", [
            ("shop_name", "Default"), ("openai_api_key", "do-not-return")])
        self.owner = {"id": 1, "business_id": 2, "role_id": 1}

    def tearDown(self):
        self.conn.close()

    def test_tenant_settings_are_namespaced_and_platform_settings_denied(self):
        with mock.patch.object(misc, "role_of", return_value="owner"), \
                mock.patch.object(deps, "role_of", return_value="owner"):
            misc.put_settings({"shop_name": "Tenant Two"}, self.owner, self.conn)
            with self.assertRaises(HTTPException) as caught:
                misc.put_settings({"ai_enabled": "1"},
                                  self.owner, self.conn)
            result = misc.get_settings(self.owner, self.conn)
        self.assertEqual(caught.exception.status_code, 403)
        self.assertEqual(result["shop_name"], "Tenant Two")
        self.assertNotIn("openai_api_key", result)
        self.assertEqual(self.conn.execute(
            "SELECT value FROM settings WHERE key='tenant:2:shop_name'"
        ).fetchone()[0], "Tenant Two")
        self.assertEqual(self.conn.execute(
            "SELECT value FROM settings WHERE key='shop_name'"
        ).fetchone()[0], "Default")

    def test_owner_audit_is_scoped_and_redacted(self):
        self.conn.execute(
            "INSERT INTO audit_log VALUES(1,1,'update','settings',NULL,?, 'now')",
            (json.dumps({"password": "plain-secret", "nested":
                         {"api_key": "also-secret"}, "shop_name": "Safe"}),))
        self.conn.execute(
            "INSERT INTO audit_log VALUES(2,2,'update','user',3,'{}','now')")
        with mock.patch.object(misc, "role_of", return_value="owner"), \
                mock.patch.object(deps, "role_of", return_value="owner"):
            result = misc.audit_list(user=self.owner, conn=self.conn)
        self.assertEqual(len(result["items"]), 1)
        raw = result["items"][0]["details"]
        self.assertNotIn("plain-secret", raw)
        self.assertNotIn("also-secret", raw)
        self.assertIn("Safe", raw)


class BackupAndPackageTests(unittest.TestCase):
    def test_online_backup_daily_contract_and_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live = root / "live.db"
            conn = file_database(live)
            try:
                name = backup.create_backup(
                    conn, db_path=live, backup_dir=root / "backups")
                self.assertTrue((root / "backups" / name).is_file())
                daily = backup.rolling_daily_backup(
                    conn, db_path=live, backup_dir=root / "backups")
                backup.rolling_daily_backup(
                    conn, db_path=live, backup_dir=root / "backups")
                self.assertEqual(daily, backup.daily_backup_filename())
                self.assertEqual(self.conn_count(conn, daily), 1)
                backup.validate_sqlite_database(
                    root / "backups" / daily, require_schema=True)
            finally:
                conn.close()

    @staticmethod
    def conn_count(conn, filename):
        return conn.execute(
            "SELECT COUNT(*) FROM backups WHERE filename=?", (filename,)
        ).fetchone()[0]

    def test_restore_is_validated_and_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live = root / "live.db"
            conn = file_database(live)
            name = backup.create_backup(
                conn, db_path=live, backup_dir=root / "backups")
            conn.execute("UPDATE users SET name='after' WHERE id=1")
            conn.commit()
            conn.close()
            safety = backup.restore_backup(
                name, db_path=live, backup_dir=root / "backups", data_dir=root)
            restored = sqlite3.connect(live)
            self.assertEqual(restored.execute(
                "SELECT name FROM users WHERE id=1").fetchone()[0], "before")
            restored.close()
            self.assertTrue((root / "backups" / safety).is_file())
            self.assertFalse(backup.maintenance_active())

    def test_corrupt_backup_is_rejected_before_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live = root / "live.db"
            file_database(live).close()
            bad = root / "backups" / "backup-20260101-corrupt.db"
            bad.parent.mkdir()
            bad.write_bytes(b"not a sqlite database")
            with self.assertRaises(ValueError):
                backup.restore_backup(
                    bad.name, db_path=live, backup_dir=bad.parent, data_dir=root)
            self.assertEqual(sqlite3.connect(live).execute(
                "SELECT name FROM users WHERE id=1").fetchone()[0], "before")

    def test_zip_traversal_is_rejected_and_valid_files_extract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live = root / "source.db"
            file_database(live).close()
            package = root / "bad.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.write(live, "universapos.db")
                archive.writestr("files/../../escape", "bad")
            with self.assertRaises(ValueError):
                backup.extract_package(package, root / "out")
            self.assertFalse((root / "escape").exists())

            good = root / "good.zip"
            with zipfile.ZipFile(good, "w") as archive:
                archive.write(live, "universapos.db")
                archive.writestr("manifest.json", "{}")
                archive.writestr("files/photo.png", b"png")
            database, uploaded = backup.extract_package(good, root / "safe")
            self.assertTrue(database.is_file())
            self.assertEqual(uploaded[0][0].read_bytes(), b"png")

    def test_expanded_member_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "large.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("universapos.db", b"more than eight bytes")
            with mock.patch.object(backup, "MAX_PACKAGE_MEMBER_BYTES", 8):
                with self.assertRaises(ValueError):
                    backup.extract_package(package, root / "out")


class ExternalConnectionTests(unittest.TestCase):
    def test_legacy_and_tenant_scopes_deny_other_users(self):
        conn = database()
        conn.executemany(
            "INSERT INTO ext_connections VALUES(?,?,?,?,?,?,?,?,?)", [
                (1, "one", "sqlite", "{}", "new", "", None, "now", 1),
                (2, "two", "sqlite", "{}", "new", "", None, "now", 2)])
        with self.assertRaises(HTTPException):
            ext._conn_row(conn, 2, {"id": 1, "business_id": 2})
        conn.execute("ALTER TABLE ext_connections ADD COLUMN business_id INTEGER")
        conn.execute("UPDATE ext_connections SET business_id=id+1")
        with mock.patch.object(deps, "role_of", return_value="owner"):
            self.assertEqual(ext._conn_row(
                conn, 1, {"id": 1, "business_id": 2})["id"], 1)
            with self.assertRaises(HTTPException):
                ext._conn_row(conn, 2, {"id": 1, "business_id": 2})
        conn.close()

    def test_new_credentials_are_encrypted_and_authenticated(self):
        with mock.patch.dict(os.environ,
                             {"POS_EXT_SECRET_KEY": "x" * 32}, clear=False):
            encoded = ext._encode("database-password")
            self.assertTrue(encoded.startswith("v1$"))
            self.assertNotIn("database-password", encoded)
            self.assertEqual(ext._decode(encoded), "database-password")
            tampered = encoded[:-4] + ("AAAA" if encoded[-4:] != "AAAA" else "BBBB")
            self.assertEqual(ext._decode(tampered), "")

    def test_unsafe_connections_are_disabled_by_default(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
                os.environ, {}, clear=True):
            candidate = Path(tmp) / "other.db"
            candidate.touch()
            with self.assertRaises(HTTPException) as sqlite_error:
                ext._sqlite_path(candidate)
            self.assertEqual(sqlite_error.exception.status_code, 403)
        with mock.patch.dict(os.environ, {"POS_EXT_NETWORK": "1"}, clear=True):
            with self.assertRaises(HTTPException) as network_error:
                ext._network_host({"host": "127.0.0.1", "port": 3306})
            self.assertEqual(network_error.exception.status_code, 403)


class UploadAndLogoutTests(unittest.TestCase):
    def test_upload_streams_limit_and_binds_file_to_tenant(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            user = {"id": 1, "business_id": 2}
            with mock.patch.object(uploads, "FILES_DIR", root), \
                    mock.patch.object(uploads, "biz_id",
                                      side_effect=lambda value: value["business_id"]), \
                    mock.patch.object(uploads, "MAX_UPLOAD_BYTES", 32):
                valid = FakeUpload("photo.png", b"\x89PNG\r\n\x1a\n" + b"image")
                result = asyncio.run(uploads.upload_file(valid, user))
                self.assertIn("/2_", result["url"])
                self.assertTrue(valid.closed)
                filename = result["url"].rsplit("/", 1)[1]
                self.assertTrue((root / filename).is_file())
                uploads.get_file(filename, user)
                with self.assertRaises(HTTPException) as denied:
                    uploads.get_file(filename, {"id": 2, "business_id": 3})
                self.assertEqual(denied.exception.status_code, 404)

                oversized = FakeUpload("photo.png", b"\x89PNG\r\n\x1a\n" + b"x" * 40)
                with self.assertRaises(HTTPException) as limited:
                    asyncio.run(uploads.upload_file(oversized, user))
                self.assertEqual(limited.exception.status_code, 413)
                self.assertTrue(oversized.closed)
                self.assertFalse(list(root.glob(".upload-*")))

    def test_logout_revokes_presented_tokens_without_current_user_dependency(self):
        class Request:
            headers = {"Authorization": "Bearer header-token"}
            cookies = {auth.COOKIE_NAME: "cookie-token"}

        response = Response()
        with mock.patch.object(auth, "destroy_session") as destroy:
            result = auth.logout(Request(), response)
        self.assertEqual(result, {"ok": True})
        self.assertEqual({call.args[0] for call in destroy.call_args_list},
                         {"header-token", "cookie-token"})
        self.assertIn("munshi_session", response.headers.get("set-cookie", ""))


if __name__ == "__main__":
    unittest.main()
