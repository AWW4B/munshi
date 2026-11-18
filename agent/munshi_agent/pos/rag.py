"""Hybrid retrieval over a shop database's schema, for free-text questions. From pos-agent.zip's rag.py.

The zip's version indexed sample rows and the distinct values of name-like columns ("Pepsi", "cash") alongside the
schema, and handed them to the model as context. Here the index is built from the schema profile alone -- table and
column names, kinds, keys -- because discovery uses metadata only: nothing a customer bought is needed to find the
table that records purchases. Verified question-and-SQL examples (the owner's thumbs-up) are added as before.

Retrieval is unchanged from the zip: a dense score (cosine on embeddings) and a lexical score (word overlap), fused
by reciprocal rank. Embeddings come from fastembed's local ONNX model when it is installed. Without it, a small
hashing embedder stands in -- still local, no key and no network, and the lexical half carries most of the weight.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from . import profile as P

DIMENSIONS = 256
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower().replace("_", " ")))


class LocalEmbedder:
    """Embeddings on this computer: fastembed if available, else feature hashing of words and word pairs."""

    def __init__(self, model_name: str = EMBED_MODEL):
        self.model, self.name = None, "hashing"
        try:
            from fastembed import TextEmbedding

            self.model, self.name = TextEmbedding(model_name), model_name
        except Exception:  # noqa: BLE001 - not installed, or the model cannot be loaded: fall back, never fail
            self.model = None

    def __call__(self, texts: list[str]) -> list[list[float]]:
        if self.model is not None:
            return [list(map(float, v)) for v in self.model.embed(texts)]
        return [self._hash(t) for t in texts]

    @staticmethod
    def _hash(text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        terms = _WORD.findall(text.lower().replace("_", " "))
        for term in terms + [f"{a} {b}" for a, b in zip(terms, terms[1:])]:
            digest = hashlib.blake2b(term.encode(), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % DIMENSIONS
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        return vector


def build_docs(prof: dict, tables: list[str]) -> list[dict]:
    """One document per allowed table (its columns and keys) and one per join between allowed tables. Metadata only."""
    allowed, docs = set(tables), []
    for t in prof["tables"]:
        if t["name"] not in allowed:
            continue
        fks = [f for f in t["foreign_keys"] if f["table"] in allowed]
        docs.append({"kind": "table", "table": t["name"], "fks": [f["table"] for f in fks],
                     "text": P.summary({"tables": [t]})})
        for f in fks:
            docs.append({"kind": "join", "table": t["name"], "fks": [],
                         "text": f"Join {t['name']} to {f['table']}: " + " AND ".join(
                             f"{t['name']}.{a} = {f['table']}.{b}" for a, b in zip(f["columns"], f["to"]))})
    return docs


class Rag:
    """The index for one shop, saved as JSON next to the agent's other state."""

    def __init__(self, path: Path):
        self.path, self.d = Path(path), None
        self._vectors: list[list[float]] = []
        self._terms: list[set[str]] = []

    def load(self) -> bool:
        if self.path.exists():
            self.d = json.loads(self.path.read_text(encoding="utf-8"))
            self._prepare()
        return self.d is not None

    def _prepare(self) -> None:
        self._vectors = [_unit(v) for v in self.d["vecs"]]
        self._terms = [words(doc["text"]) for doc in self.d["docs"]]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.d), encoding="utf-8")
        self._prepare()

    def set(self, meta: dict, docs: list[dict], vecs: list[list[float]]) -> None:
        self.d = {**meta, "docs": docs, "vecs": vecs}
        self.save()

    def add_example(self, question: str, sql: str, vec: list[float]) -> None:
        self.d["docs"].append({"kind": "example", "table": "", "fks": [], "text": f"Q: {question}\nSQL: {sql}"})
        self.d["vecs"].append(vec)
        self.save()

    def clear(self) -> None:
        self.d = None
        self.path.unlink(missing_ok=True)

    def retrieve(self, question: str, qvec: list[float], k: int = 14) -> list[dict]:
        """Reciprocal-rank fusion of the dense and lexical rankings, as in the zip."""
        if not self.d or not self.d["docs"]:
            return []
        q = _unit(qvec)
        dense = [sum(a * b for a, b in zip(v, q)) for v in self._vectors]
        qt = words(question)
        lexical = [len(qt & t) / (len(qt) + 1e-9) for t in self._terms]
        fused = [1 / (60 + r1) + 1 / (60 + r2) for r1, r2 in zip(_ranks(dense), _ranks(lexical))]
        order = sorted(range(len(fused)), key=lambda i: -fused[i])
        return [self.d["docs"][i] for i in order[:k]]


def _unit(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1e-9
    return [x / norm for x in vector]


def _ranks(scores: list[float]) -> list[int]:
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    ranks = [0] * len(scores)
    for rank, index in enumerate(order):
        ranks[index] = rank
    return ranks
