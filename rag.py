"""Local-only RAG persistence and hybrid dense/keyword retrieval."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from pathlib import Path

import numpy as np
from sqlalchemy import inspect, text

PII = re.compile(r"(email|phone|mobile|card|password|pass|address|cnic|ssn|token|salary|secret|api_key)", re.I)
VAL_COLS = re.compile(r"(name|title|item|product|category|brand|type|status|method|mode|unit|payment|size|color|shift|branch|store)", re.I)
MAX_VALUE_DOCS = 150


def atomic_write_text(path: str | Path, content: str, mode: int = 0o600) -> None:
    """Write in the same directory, fsync, then atomically replace with mode 600."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", dir=destination.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        os.chmod(destination, mode)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        Path(temporary).unlink(missing_ok=True)
        raise


def tokens(s):
    return set(re.findall(r"[a-z0-9]+", s.lower().replace("_", " ")))


def build_docs(engine, tables, log=print):
    """Build local docs. Sample values later sent to cloud are explicitly documented."""
    insp, q, docs, nval = inspect(engine), engine.dialect.identifier_preparer.quote, [], 0
    with engine.connect() as c:
        for t in tables:
            cols, fks = insp.get_columns(t), insp.get_foreign_keys(t)
            pk = set(insp.get_pk_constraint(t).get("constrained_columns") or [])
            try:
                n = c.execute(text(f"SELECT COUNT(*) FROM {q(t)}")).scalar()
            except Exception:
                n = "?"
            try:
                rows = c.execute(text(f"SELECT * FROM {q(t)} LIMIT 2")).mappings().all()
                samples = [{k: ("***" if PII.search(k) else str(v)[:40]) for k, v in r.items()} for r in rows]
            except Exception:
                samples = []
            fk_txt = [f"{f['constrained_columns']} -> {f['referred_table']}{f['referred_columns']}" for f in fks]
            docs.append({"kind": "table", "table": t, "fks": [f["referred_table"] for f in fks if f["referred_table"] in tables],
                "text": f"Table {t} ({n} rows)\nColumns: " + ", ".join(f"{x['name']} {x['type']}{' PK' if x['name'] in pk else ''}" for x in cols)
                + (f"\nForeign keys: {'; '.join(fk_txt)}" if fk_txt else "")
                + (f"\nSample rows: {json.dumps(samples, default=str)}" if samples else "")})
            for f in fks:
                if f["referred_table"] in tables:
                    docs.append({"kind": "join", "table": t, "fks": [],
                        "text": f"Join {t} to {f['referred_table']}: " + " AND ".join(
                            f"{t}.{a} = {f['referred_table']}.{b}" for a, b in zip(f["constrained_columns"], f["referred_columns"]))})
            for col in cols:
                name = col["name"]
                if nval >= MAX_VALUE_DOCS or PII.search(name) or not VAL_COLS.search(name):
                    continue
                try:
                    vals = [r[0] for r in c.execute(text(f"SELECT DISTINCT {q(name)} FROM {q(t)} WHERE {q(name)} IS NOT NULL LIMIT 3001"))]
                except Exception:
                    continue
                if 0 < len(vals) <= 3000 and all(isinstance(v, str) for v in vals):
                    for i in range(0, len(vals), 40):
                        if nval >= MAX_VALUE_DOCS:
                            break
                        docs.append({"kind": "values", "table": t, "fks": [],
                            "text": f"Values of {t}.{name}: " + " | ".join(v[:40] for v in vals[i:i + 40])})
                        nval += 1
            log(f"Read {t}")
    return docs


class Rag:
    def __init__(self, path):
        self.path, self.d = Path(path), None
        self._lock = threading.RLock()

    def load(self):
        with self._lock:
            if self.path.exists():
                self.d = json.loads(self.path.read_text(encoding="utf-8"))
                self._prep()
            return self.d is not None

    def _prep(self):
        V = np.array(self.d["vecs"], dtype=np.float32).reshape(len(self.d["docs"]), -1)
        self.V = V / (np.linalg.norm(V, axis=1, keepdims=True) + 1e-9)
        self.T = [tokens(x["text"]) for x in self.d["docs"]]

    def save(self):
        with self._lock:
            self._prep()
            atomic_write_text(self.path, json.dumps(self.d))

    def set(self, meta, docs, vecs):
        with self._lock:
            self.d = {**meta, "docs": docs, "vecs": vecs}
            self.save()

    def add_example(self, q, sql, vec):
        with self._lock:
            if self.d is None:
                raise ValueError("Connect and build an index before saving feedback")
            self.d["docs"].append({"kind": "example", "table": "", "fks": [], "text": f"Q: {q}\nSQL: {sql}"})
            self.d["vecs"].append(vec)
            self.save()

    def clear(self):
        with self._lock:
            self.d = None
            self.path.unlink(missing_ok=True)

    def snapshot(self):
        with self._lock:
            return self.d.copy() if self.d else None

    def retrieve(self, q, qv, k=14):
        with self._lock:
            qv = np.asarray(qv, dtype=np.float32)
            qv /= np.linalg.norm(qv) + 1e-9
            dense = self.V @ qv
            qt = tokens(q)
            lex = np.array([len(qt & t) / (len(qt) + 1e-9) for t in self.T])

            def rank(s):
                r = np.empty(len(s))
                r[np.argsort(-s)] = np.arange(len(s))
                return r

            fused = 1 / (60 + rank(dense)) + 1 / (60 + rank(lex))
            return [self.d["docs"][i] for i in np.argsort(-fused)[:k]]
