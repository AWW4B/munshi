"""The shop's own database: keys, encryption, user-defined tables, backup and restore."""

import base64
import sqlite3
import sys
import time

import pytest
from munshi_agent.localdb import backup as bk
from munshi_agent.localdb import keys as K
from munshi_agent.localdb.custom import CustomTables, CustomTableError
from munshi_agent.localdb.db import EncryptionUnavailable, ShopDatabase, sqlcipher3

pytestmark = pytest.mark.skipif(sqlcipher3 is None, reason="sqlcipher3 is not installed")


@pytest.fixture
def shop(tmp_path):
    db, recovery = ShopDatabase.open_with_keyfile(tmp_path / "shop")
    yield db, recovery, tmp_path / "shop"
    try:
        db.close()
    except Exception:  # noqa: BLE001 - already closed by the test
        pass


# ------------------------------------------------------------------ keys
def test_recovery_keys_are_long_readable_and_forgiving():
    key = K.new_recovery_key()
    assert len(key) == 8 * 4 + 7 and set(key.replace("-", "")) <= set(K._ALPHABET)
    assert K.normalise_recovery_key(key.lower().replace("-", " ")) == K.normalise_recovery_key(key)
    assert K.new_recovery_key() != key


def test_recovery_wrap_round_trips_and_rejects_wrong_keys():
    database_key, recovery = K.new_database_key(), K.new_recovery_key()
    wrapped = K.wrap_with_recovery_key(database_key, recovery)
    assert database_key not in base64.b64decode(wrapped["blob"])
    assert K.unwrap_with_recovery_key(wrapped, recovery) == database_key
    assert K.unwrap_with_recovery_key(wrapped, recovery.lower()) == database_key
    with pytest.raises(K.KeyError_, match="does not open"):
        K.unwrap_with_recovery_key(wrapped, K.new_recovery_key())
    with pytest.raises(K.KeyError_, match="wrong length"):
        K.unwrap_with_recovery_key(wrapped, "ABCD-EFGH")


def test_machine_sealing_hides_the_key_and_round_trips():
    key = K.new_database_key()
    sealed = K.seal(key)
    assert sealed["protection"] == K.machine_protection()
    if sealed["protection"] == "dpapi-machine":
        assert key not in base64.b64decode(sealed["blob"])
        tampered = dict(sealed, blob=base64.b64encode(base64.b64decode(sealed["blob"])[:-3] + b"xyz").decode())
        with pytest.raises(K.KeyError_):
            K.unseal(tampered)
    assert K.unseal(sealed) == key


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows only")
def test_a_sealed_key_is_bound_to_the_application_entropy(monkeypatch):
    sealed = K.seal(K.new_database_key())
    monkeypatch.setattr(K, "ENTROPY", b"some other application")
    with pytest.raises(K.KeyError_):
        K.unseal(sealed)


# ------------------------------------------------------------------ the encrypted file
def test_the_database_file_is_encrypted_and_needs_its_key(shop):
    db, recovery, directory = shop
    assert db.encryption == "sqlcipher" and recovery
    with db.tx() as c:
        c.execute("INSERT INTO customers (id, name, phone, created_at, updated_at) VALUES ('c1', 'Ayesha Bibi', '0300-1234567', 1, 1)")
    db.close()
    raw = (directory / "shop.db").read_bytes()
    assert b"Ayesha" not in raw and b"0300-1234567" not in raw and not raw.startswith(b"SQLite format 3")
    with pytest.raises(sqlite3.DatabaseError):
        sqlite3.connect(directory / "shop.db").execute("SELECT * FROM customers")
    with pytest.raises(EncryptionUnavailable, match="wrong key"):
        ShopDatabase(directory / "shop.db", K.new_database_key(), create=False)
    with pytest.raises(EncryptionUnavailable, match="without a key"):
        ShopDatabase(directory / "shop.db", None)
    reopened, again = ShopDatabase.open_with_keyfile(directory)
    assert again is None and reopened.one("SELECT name FROM customers")["name"] == "Ayesha Bibi"       # the recovery key is shown once, never again
    reopened.close()


def test_the_local_audit_log_is_append_only(shop):
    db, _, _ = shop
    db.audit("test.action", "x")
    for statement in ("UPDATE local_audit SET action = 'x'", "DELETE FROM local_audit"):
        with pytest.raises(Exception, match="append-only"):
            with db.tx() as c:
                c.execute(statement)


def test_ledger_entries_reject_impossible_values(shop):
    db, _, _ = shop
    with pytest.raises(Exception):
        with db.tx() as c:
            c.execute("INSERT INTO entries (id, kind, amount, status, created_at) VALUES ('e', 'gift', 5, 'draft', 1)")
    with pytest.raises(Exception):
        with db.tx() as c:
            c.execute("INSERT INTO entries (id, kind, amount, status, created_at) VALUES ('e', 'sale', -5, 'draft', 1)")


# ------------------------------------------------------------------ user-defined tables
@pytest.fixture
def tables(shop):
    return CustomTables(shop[0], actor="owner"), shop[0]


DELIVERY = [{"label": "Customer", "type": "text", "required": True}, {"label": "Amount", "type": "money"}, {"label": "Delivered on", "type": "date"},
            {"label": "Done", "type": "boolean"}, {"label": "Route", "type": "choice", "choices": ["North", "South"]}, {"label": "Boxes", "type": "integer"}]


def test_an_owner_can_define_a_table_in_any_language_and_use_it(tables):
    custom, db = tables
    table = custom.create_table("ڈلیوری رجسٹر", DELIVERY, "Daily deliveries")
    assert table["label"] == "ڈلیوری رجسٹر" and [c["label"] for c in table["columns"]][:2] == ["Customer", "Amount"]
    assert table["physical"].startswith("ct_") and all(c["physical"].startswith("c_") for c in table["columns"])
    ids = {c["label"]: c["id"] for c in table["columns"]}
    row = custom.insert(table["id"], {ids["Customer"]: "Bilal", "Amount": "1,250.456", "Delivered on": "2026-11-16", "Done": "yes", "Route": "North", "Boxes": "3"})
    result = custom.rows(table["id"])
    assert result["total"] == 1
    stored = result["rows"][0]
    assert stored["_id"] == row and stored[ids["Amount"]] == 1250.46 and stored[ids["Done"]] is True and stored[ids["Boxes"]] == 3
    assert stored[ids["Delivered on"]] == "2026-11-16" and result["columns"][2]["type"] == "date"
    custom.update(table["id"], row, {"Amount": 99})
    assert custom.rows(table["id"])["rows"][0][ids["Amount"]] == 99
    custom.delete(table["id"], row)
    assert custom.rows(table["id"])["total"] == 0


def test_names_are_labels_never_sql(tables):
    custom, db = tables
    nasty = "x'); DROP TABLE customers;--"
    table = custom.create_table(nasty, [{"label": 'a" OR 1=1 --', "type": "text"}, {"label": "b", "type": "text"}])
    custom.insert(table["id"], {'a" OR 1=1 --': "'; DELETE FROM entries; --", "b": "ok"})
    assert db.one("SELECT COUNT(*) AS n FROM customers")["n"] == 0 and db.one("SELECT name FROM sqlite_master WHERE name = 'customers'")
    assert nasty not in table["physical"] and table["physical"].replace("_", "").isalnum()
    assert custom.rows(table["id"], [{"column": 'a" OR 1=1 --', "op": "contains", "value": "DELETE"}])["total"] == 1
    for bad in ("", "   ", "line\nbreak", "x" * 81):
        with pytest.raises(CustomTableError):
            custom.create_table(bad, [{"label": "c", "type": "text"}])


def test_validation_explains_what_to_fix(tables):
    custom, _ = tables
    table = custom.create_table("T", DELIVERY)
    cases = [({"Amount": "abc"}, "an amount"), ({"Boxes": "2.5"}, "whole number"), ({"Delivered on": "16/11/2026"}, "date like"), ({"Done": "maybe"}, "yes or no"),
             ({"Route": "East"}, "North, South"), ({"Amount": "1"}, "'Customer' is required"), ({"Nope": 1}, "no column 'Nope'"), ({"Customer": "x" * 2001}, "shorter text"),
             ({"Customer": "a", "Amount": float("inf")}, "an amount"), ({"Customer": "a", "Boxes": True}, "whole number")]
    for values, expected in cases:
        values = values if "required" in expected else {"Customer": "a", **values}
        with pytest.raises(CustomTableError, match=expected):
            custom.insert(table["id"], values)
    assert custom.rows(table["id"])["total"] == 0                       # nothing half-saved


def test_filters_ordering_and_paging(tables):
    custom, _ = tables
    table = custom.create_table("Sales", [{"label": "Item", "type": "text"}, {"label": "Qty", "type": "integer"}, {"label": "Note", "type": "text"}])
    for i in range(25):
        custom.insert(table["id"], {"Item": f"Item {i % 5}", "Qty": i, "Note": None if i % 2 else "100% sure_ok"})
    assert custom.rows(table["id"], [{"column": "Qty", "op": "gte", "value": 20}])["total"] == 5
    assert custom.rows(table["id"], [{"column": "Item", "op": "eq", "value": "Item 3"}])["total"] == 5
    assert custom.rows(table["id"], [{"column": "Item", "op": "startswith", "value": "Item"}, {"column": "Qty", "op": "lt", "value": 5}])["total"] == 5
    assert custom.rows(table["id"], [{"column": "Note", "op": "is_null"}])["total"] == 12
    assert custom.rows(table["id"], [{"column": "Note", "op": "contains", "value": "100%"}])["total"] == 13          # % and _ are literal, not wildcards
    assert custom.rows(table["id"], [{"column": "Note", "op": "contains", "value": "e_o"}])["total"] == 13
    assert custom.rows(table["id"], [{"column": "Note", "op": "contains", "value": "%"}])["total"] == 13
    assert custom.rows(table["id"], [{"column": "Qty", "op": "in", "value": [1, 2, 3]}])["total"] == 3
    page = custom.rows(table["id"], order_by="Qty", descending=True, limit=10, offset=10)
    assert [r[table["columns"][1]["id"]] for r in page["rows"]] == list(range(14, 4, -1)) and page["total"] == 25
    with pytest.raises(CustomTableError):
        custom.rows(table["id"], [{"column": "Qty", "op": "drop", "value": 1}])
    with pytest.raises(CustomTableError):
        custom.rows(table["id"], [{"column": "Qty", "op": "eq", "value": "abc"}])
    with pytest.raises(CustomTableError):
        custom.rows(table["id"], order_by="Qty; DROP TABLE x")


def test_changing_structure_safely(tables):
    custom, db = tables
    table = custom.create_table("Rent", [{"label": "Tenant", "type": "text"}, {"label": "Amount", "type": "money"}])
    custom.insert(table["id"], {"Tenant": "Imran", "Amount": 20000})
    with pytest.raises(CustomTableError, match="already has rows"):
        custom.add_column(table["id"], {"label": "Phone", "type": "text", "required": True})
    table = custom.add_column(table["id"], {"label": "Phone", "type": "text"})
    assert custom.rows(table["id"])["rows"][0][table["columns"][2]["id"]] is None            # old rows get an empty value
    with pytest.raises(CustomTableError, match="already a column"):
        custom.add_column(table["id"], {"label": "phone", "type": "text"})
    custom.rename_column(table["id"], "Amount", "Monthly rent")
    assert [c["label"] for c in custom.get_table(table["id"])["columns"]] == ["Tenant", "Monthly rent", "Phone"]
    custom.archive_column(table["id"], "Phone")
    assert [c["label"] for c in custom.get_table(table["id"])["columns"]] == ["Tenant", "Monthly rent"]
    custom.archive_column(table["id"], "Monthly rent")
    with pytest.raises(CustomTableError, match="at least one"):
        custom.archive_column(table["id"], "Tenant")
    actions = [r["action"] for r in db.all("SELECT action FROM local_audit")]
    assert "custom.table_create" in actions and "custom.column_add" in actions and "custom.column_archive" in actions


def test_tables_are_archived_before_they_can_be_deleted_and_only_by_typing_the_name(tables):
    custom, db = tables
    table = custom.create_table("Old register", [{"label": "Note", "type": "text"}])
    for i in range(3):
        custom.insert(table["id"], {"Note": str(i)})
    with pytest.raises(CustomTableError, match="Archive the table first"):
        custom.delete_table_permanently(table["id"], "Old register")
    custom.archive_table(table["id"])
    assert custom.list_tables() == [] and len(custom.list_tables(include_archived=True)) == 1
    assert "Note" in custom.export_csv(table["id"]) and custom.export_csv(table["id"]).count("\n") == 4           # data of an archived table is still exportable
    custom.create_table("Old register", [{"label": "Note", "type": "text"}])                                       # the name is free again
    with pytest.raises(CustomTableError, match="exists now"):
        custom.restore_table(table["id"])
    with pytest.raises(CustomTableError, match="exactly"):
        custom.delete_table_permanently(table["id"], "old register")
    assert custom.delete_table_permanently(table["id"], "Old register") == 3
    assert db.one("SELECT COUNT(*) AS n FROM custom_tables WHERE id = ?", (table["id"],))["n"] == 0


def test_limits_protect_the_shop_pc(tables, monkeypatch):
    from munshi_agent.localdb import custom as module

    custom, _ = tables
    monkeypatch.setattr(module, "MAX_TABLES", 2)
    custom.create_table("A", [{"label": "x", "type": "text"}])
    with pytest.raises(CustomTableError, match="already have a table called 'a'"):
        custom.create_table("a", [{"label": "x", "type": "text"}])
    custom.create_table("B", [{"label": "x", "type": "text"}])
    with pytest.raises(CustomTableError, match="up to 2 tables"):
        custom.create_table("C", [{"label": "x", "type": "text"}])
    with pytest.raises(CustomTableError, match="between 1 and"):
        module.CustomTables(custom.db).create_table("Z", [])
    monkeypatch.setattr(module, "MAX_ROWS", 2)
    table = custom.get_table(custom.list_tables()[0]["id"])
    custom.insert(table["id"], {"x": "1"})
    custom.insert(table["id"], {"x": "2"})
    with pytest.raises(CustomTableError, match="up to 2"):
        custom.insert(table["id"], {"x": "3"})


def test_csv_export_neutralises_spreadsheet_formulas_and_import_is_all_or_nothing(tables):
    custom, _ = tables
    table = custom.create_table("People", [{"label": "Name", "type": "text", "required": True}, {"label": "Age", "type": "integer"}])
    custom.insert(table["id"], {"Name": "=HYPERLINK(\"http://evil\")", "Age": 30})
    exported = custom.export_csv(table["id"])
    assert "'=HYPERLINK" in exported and "\n=HYPERLINK" not in exported
    good = "Name,Age\nAli,41\nSana,29\n,\n"
    bad = "Name,Age\nAli,41\n,30\nSana,old\n"
    assert custom.import_csv(table["id"], bad)["created"] == 0 and len(custom.import_csv(table["id"], bad)["errors"]) == 2
    assert custom.rows(table["id"])["total"] == 1                                    # the bad file added nothing
    assert custom.import_csv(table["id"], good, dry_run=True) == {"created": 0, "would_create": 2, "errors": [], "dry_run": True}
    assert custom.import_csv(table["id"], good)["created"] == 2 and custom.rows(table["id"])["total"] == 3
    mapped = custom.import_csv(table["id"], "Full name,Years\nZara,22\n", mapping={"Full name": "Name", "Years": "Age"})
    assert mapped["created"] == 1
    with pytest.raises(CustomTableError, match="None of the file's headings"):
        custom.import_csv(table["id"], "Foo,Bar\n1,2\n")
    with pytest.raises(CustomTableError, match="too large"):
        custom.import_csv(table["id"], "Name\n" + "x" * (5 * 1024 * 1024))


# ------------------------------------------------------------------ backup, restore, export, delete
def test_backup_and_restore_on_a_new_pc_with_the_recovery_key(shop, tmp_path):
    db, recovery, directory = shop
    custom = CustomTables(db)
    table = custom.create_table("Notes", [{"label": "Text", "type": "text"}])
    custom.insert(table["id"], {"Text": "keep this"})
    with db.tx() as c:
        c.execute("INSERT INTO customers (id, name, created_at, updated_at) VALUES ('c1', 'Ayesha', 1, 1)")
    usb = tmp_path / "usb-drive"
    file = bk.create_backup(db, directory, usb)
    assert file.suffix == bk.SUFFIX and bk.verify_backup(file)["encryption"] == "sqlcipher"
    assert b"Ayesha" not in file.read_bytes() and b"keep this" not in file.read_bytes()                   # the backup is encrypted too
    new_pc = tmp_path / "new-pc" / "shop"
    restored = bk.restore_backup(file, new_pc, recovery.lower())
    assert restored.one("SELECT name FROM customers")["name"] == "Ayesha"
    assert CustomTables(restored).rows(table["id"])["rows"][0][table["columns"][0]["id"]] == "keep this"
    assert restored.all("SELECT action FROM local_audit WHERE action = 'backup.restore'")
    restored.close()
    reopened, again = ShopDatabase.open_with_keyfile(new_pc)                                                # sealed for the new machine, opens without the recovery key
    assert again is None and reopened.one("SELECT COUNT(*) AS n FROM customers")["n"] == 1
    reopened.close()


def test_restore_refuses_wrong_keys_damage_and_accidental_overwrite(shop, tmp_path):
    db, recovery, directory = shop
    file = bk.create_backup(db, directory, tmp_path / "b")
    with pytest.raises(bk.BackupError, match="does not open"):
        bk.restore_backup(file, tmp_path / "n1", K.new_recovery_key())
    assert not (tmp_path / "n1" / "shop.db").exists()                                                       # nothing was left behind
    damaged = tmp_path / ("damaged" + bk.SUFFIX)
    data = bytearray(file.read_bytes())
    data[len(data) // 2] ^= 0xFF
    damaged.write_bytes(bytes(data))
    with pytest.raises(bk.BackupError, match="damaged|valid"):
        bk.verify_backup(damaged)
    (tmp_path / "junk").write_bytes(b"not a zip")
    with pytest.raises(bk.BackupError, match="not a valid"):
        bk.verify_backup(tmp_path / "junk")
    db.close()
    with pytest.raises(bk.BackupError, match="already has a shop database"):
        bk.restore_backup(file, directory, recovery)
    replaced = bk.restore_backup(file, directory, recovery, replace=True)
    replaced.close()
    assert list(directory.glob("shop.db.replaced-*")) and list(directory.glob("keys.json.replaced-*"))       # the old files were moved aside, not destroyed


def test_backups_are_rotated_and_taken_while_the_database_is_in_use(shop, tmp_path):
    db, _, directory = shop
    made = []
    for i in range(4):
        with db.tx() as c:
            c.execute("INSERT INTO customers (id, name, created_at, updated_at) VALUES (?, ?, 1, 1)", (f"c{i}", f"N{i}"))
        made.append(bk.create_backup(db, directory, tmp_path / "rot", keep=2))
        time.sleep(1.05)
    assert sorted(p.name for p in (tmp_path / "rot").iterdir()) == sorted(p.name for p in made[-2:])


def test_export_everything_and_delete_everything(shop, tmp_path):
    import zipfile

    db, _, directory = shop
    CustomTables(db).create_table("Extra", [{"label": "v", "type": "text"}])
    with db.tx() as c:
        c.execute("INSERT INTO customers (id, name, created_at, updated_at) VALUES ('c1', '=cmd|calc', 1, 1)")
    out = bk.export_everything(db, tmp_path / "exports")
    with zipfile.ZipFile(out) as z:
        assert {"customers.csv", "entries.csv", "custom-Extra.csv"} <= set(z.namelist())
        assert "'=cmd|calc" in z.read("customers.csv").decode()
    backups = directory / "backups"
    kept = bk.create_backup(db, directory, backups)
    with pytest.raises(bk.BackupError, match="Type DELETE"):
        bk.delete_everything(db, directory, "yes")
    remaining = bk.delete_everything(db, directory, "delete")
    assert remaining == [str(kept)] and not (directory / "shop.db").exists() and not (directory / "keys.json").exists()
