"""Evidence retrieval: a transparent BM25 index over stored evidence passages.

Retrieval is independent of the language model. Every passage returned has an ID that exists
in `evidence_passages`; nothing is generated."""

from __future__ import annotations

import math
import threading
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import EvidencePassage, Source
from app.pipeline.text import content_tokens


@dataclass(frozen=True)
class RetrievedPassage:
    passage_id: str
    score: float
    method: str


class BM25Index:
    def __init__(self, docs: list[tuple[str, str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.ids: list[str] = []
        self.tfs: list[Counter[str]] = []
        self.lens: list[int] = []
        df: Counter[str] = Counter()
        for pid, text in docs:
            toks = content_tokens(text)
            tf = Counter(toks)
            self.ids.append(pid)
            self.tfs.append(tf)
            self.lens.append(len(toks))
            df.update(tf.keys())
        self.n = len(self.ids)
        self.avgdl = (sum(self.lens) / self.n) if self.n else 0.0
        self.idf = {t: math.log(1 + (self.n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self.postings: dict[str, list[int]] = {}
        for i, tf in enumerate(self.tfs):
            for t in tf:
                self.postings.setdefault(t, []).append(i)

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        q = list(dict.fromkeys(content_tokens(query)))
        scores: dict[int, float] = {}
        for t in q:
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i in self.postings[t]:
                f = self.tfs[i][t]
                denom = f + self.k1 * (1 - self.b + self.b * self.lens[i] / (self.avgdl or 1))
                scores[i] = scores.get(i, 0.0) + idf * f * (self.k1 + 1) / denom
        ranked = sorted(scores.items(), key=lambda x: (-x[1], self.ids[x[0]]))[:k]
        return [(self.ids[i], s) for i, s in ranked]


class LocalBM25Retriever:
    """Searches the shared corpus, or only the documents of one analysis if `analysis_id` is given.

    The shared index is cached per process and rebuilt when the passage count changes. A user's documents
    are small, so their index is built for each check and never cached.
    """

    method = "bm25_local"
    _lock = threading.Lock()
    _cache: dict[str, tuple[int, BM25Index]] = {}

    def __init__(self, db: Session, analysis_id: str | None = None) -> None:
        self.db = db
        self.analysis_id = analysis_id
        self._own: BM25Index | None = None

    def _index(self) -> BM25Index:
        rows_of = select(EvidencePassage.id, EvidencePassage.text).join(Source)
        if self.analysis_id is not None:
            if self._own is None:
                rows = self.db.execute(rows_of.where(Source.analysis_id == self.analysis_id)).all()
                self._own = BM25Index([(r[0], r[1]) for r in rows])
            return self._own
        shared = Source.analysis_id.is_(None)
        key = str(self.db.get_bind().url)
        count = self.db.scalar(select(func.count(EvidencePassage.id)).join(Source).where(shared)) or 0
        with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] == count:
                return cached[1]
            rows = self.db.execute(rows_of.where(shared)).all()
            idx = BM25Index([(r[0], r[1]) for r in rows])
            self._cache[key] = (count, idx)
            return idx

    @classmethod
    def invalidate(cls) -> None:
        with cls._lock:
            cls._cache.clear()

    def retrieve(self, query: str, k: int) -> list[RetrievedPassage]:
        return [RetrievedPassage(pid, s, self.method) for pid, s in self._index().search(query, k)]
