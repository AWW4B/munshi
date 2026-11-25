"""Hybrid-lite retrieval over the schema knowledge base.

NL2SQL uses vector + BM25 hybrid retrieval with a reranker. For a POS schema
(~30 tables) a well-tuned BM25 over schema KB documents + FK-neighbor expansion
reaches the same table selection quality with zero heavy dependencies. Vectors
can be layered in later (see README "Extending").
"""
import math
import re
from collections import Counter

from .schema_kb import KNOWN_JOINS

_TOKEN_RE = re.compile(r"[a-zA-Z\u0600-\u06FF0-9]+")

# Always-candidate core tables when retrieval scores are all zero (cold start)
CORE_TABLES = ["sales", "sale_items", "products", "customers", "payments", "expenses"]


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


class BM25:
    """Standard Okapi BM25 (k1=1.5, b=0.75)."""

    def __init__(self, documents: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.doc_tokens = [tokenize(d) for d in documents]
        self.doc_len = [max(1, len(t)) for t in self.doc_tokens]
        self.avgdl = sum(self.doc_len) / len(self.doc_len) if self.doc_len else 1.0
        self.df: Counter = Counter()
        for toks in self.doc_tokens:
            self.df.update(set(toks))
        self.N = len(documents)

    def _idf(self, term: str) -> float:
        n = self.df.get(term, 0)
        return math.log((self.N - n + 0.5) / (n + 0.5) + 1.0)

    def score(self, query: str, idx: int) -> float:
        q_terms = tokenize(query)
        doc = self.doc_tokens[idx]
        tf = Counter(doc)
        dl = self.doc_len[idx]
        score = 0.0
        for term in q_terms:
            f = tf.get(term, 0)
            if not f:
                continue
            score += self._idf(term) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
        return score

    def scores(self, query: str) -> list[float]:
        return [self.score(query, i) for i in range(self.N)]


def _neighbor_map() -> dict[str, set[str]]:
    """table → directly joinable tables, parsed from the static relationship map."""
    neighbors: dict[str, set[str]] = {}
    for j in KNOWN_JOINS:
        sides = [s.strip() for s in j.split("=")]
        if len(sides) != 2:
            continue
        ta = sides[0].split(".")[0].strip()
        tb = sides[1].split(".")[0].strip()
        neighbors.setdefault(ta, set()).add(tb)
        neighbors.setdefault(tb, set()).add(ta)
    return neighbors


def select_tables(question: str, docs: list[dict], max_tables: int = 8) -> tuple[set[str], list[dict]]:
    """Pick the tables relevant to the question.

    Returns (selected_table_set, docs_for_those_tables_including_joins_doc).
    """
    table_docs = [d for d in docs if d["kind"] == "table"]
    joins_docs = [d for d in docs if d["kind"] == "joins"]
    bm25 = BM25([d["text"] for d in table_docs])
    scores = bm25.scores(question)

    ranked = sorted(zip(scores, table_docs), key=lambda x: -x[0])
    selected: list[str] = []
    for s, d in ranked:
        if s > 0 and len(selected) < 5:
            selected.append(d["table"])

    # cold start / no lexical hit → fall back to the core POS tables
    if not selected:
        available = {d["table"] for d in table_docs}
        selected = [t for t in CORE_TABLES if t in available]

    # one-hop FK expansion so joins are always possible
    nmap = _neighbor_map()
    available = {d["table"] for d in table_docs}
    expanded = list(selected)
    for t in selected:
        for n in nmap.get(t, ()):  # noqa: B007
            if n in available and n not in expanded and len(expanded) < max_tables:
                expanded.append(n)

    chosen = set(expanded[:max_tables])
    docs_out = [d for d in table_docs if d["table"] in chosen] + joins_docs
    return chosen, docs_out
