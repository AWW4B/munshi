"""Find candidate POS databases on this computer. From pos-agent.zip's agent.py (`scan`, `sqlite_score`).

Walks the usual places a POS keeps its data, opens each SQLite file read-only, and scores it by how many of its
table names look like a shop's (sale, invoice, product, stock ...). Only table *names* are read -- never a row.

The walk is bounded in time and depth and skips system and package folders, so it finishes on a slow PC with a big
disk. Database servers (MySQL, PostgreSQL, SQL Server) listening locally are noted, not opened: the agent reads
SQLite files, and says so, rather than guessing at a server's credentials.
"""

from __future__ import annotations

import os
import socket
import sqlite3
import time
from pathlib import Path

POS_WORDS = ("sale", "invoice", "product", "item", "order", "transaction", "customer", "stock", "inventory", "receipt",
             "payment", "category", "trx", "bill", "price", "entry", "khata", "ledger")
SKIP = {"node_modules", ".git", "windows", "$recycle.bin", "system volume information", "__pycache__", "site-packages",
        "temp", "cache", "appdata\\local\\microsoft", ".venv", "venv"}
SUFFIXES = (".db", ".sqlite", ".sqlite3", ".db3")
MAX_DEPTH = 6


def sqlite_score(path: Path, preferred: str = "") -> int:
    """How much a file looks like a POS database: -1 if it is not SQLite or has one table or none, else the number of
    shop-like table names (plus a large bonus if the path names the POS the owner said they use)."""
    try:
        with open(path, "rb") as handle:
            if handle.read(16) != b"SQLite format 3\x00":
                return -1
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=1)
        try:
            names = [r[0].lower() for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - locked, encrypted, damaged: not a candidate
        return -1
    if len(names) <= 1:
        return -1
    score = sum(any(word in name for word in POS_WORDS) for name in names)
    if score > 0 and preferred and preferred.lower() in str(path).lower():
        score += 500
    return score


def default_roots() -> list[Path]:
    roots = [Path.home()]
    if os.name == "nt":
        for value in (os.environ.get("ProgramData", ""), os.environ.get("ProgramFiles", ""),
                      os.environ.get("ProgramFiles(x86)", ""), "C:\\xampp", "D:\\", "E:\\"):
            if value and Path(value).exists():
                roots.append(Path(value))
    else:
        roots += [Path(p) for p in ("/opt", "/var/lib", "/srv") if Path(p).exists()]
    return roots


def scan(roots: list[Path] | None = None, max_seconds: float = 30, preferred: str = "") -> dict:
    """Candidate POS files, best first, and any local database servers noticed on the way."""
    end, found = time.monotonic() + max_seconds, []
    for root in roots if roots is not None else default_roots():
        if time.monotonic() > end:
            break
        base_depth = str(root).count(os.sep)
        for directory, dirs, files in os.walk(root):
            if time.monotonic() > end:
                break
            dirs[:] = [d for d in dirs if d.lower() not in SKIP and directory.count(os.sep) - base_depth < MAX_DEPTH]
            for name in files:
                if name.lower().endswith(SUFFIXES):
                    path = Path(directory) / name
                    score = sqlite_score(path, preferred)
                    if score > 0:
                        found.append({"path": str(path), "score": score})
    servers = []
    for label, port in (("MySQL", 3306), ("PostgreSQL", 5432), ("SQL Server", 1433)):
        with socket.socket() as probe:
            probe.settimeout(0.3)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                servers.append(f"{label} on port {port}")
    return {"candidates": sorted(found, key=lambda c: -c["score"]), "servers": servers,
            "timed_out": time.monotonic() > end}
