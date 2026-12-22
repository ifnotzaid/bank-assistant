"""Retrieval: BM25 keyword search, dense embeddings, and reciprocal rank fusion
(RRF) of the two.

BM25 is good at exact terms such as "KKDF", "FAST" or a fee code and needs no
API. Embeddings are good at paraphrases and at matching an English question to
a Turkish passage. All three modes are kept so the evaluation can compare them.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from .ingest import Chunk
from .text import tokenize

RRF_K = 60
EMBED_BATCH = 50
EMBED_COOLDOWN = 60  # seconds to use keyword search after embeddings failed
log = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = [Counter(d) for d in docs]
        self.lens = np.array([len(d) for d in docs], dtype=float)
        self.avg = float(self.lens.mean()) if len(docs) else 0.0
        df: Counter = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        out = np.zeros(len(self.docs))
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in query:
                f = d.get(t)
                if not f:
                    continue
                s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg))
            out[i] = s
        return out


@dataclass
class Hit:
    chunk: Chunk
    score: float
    bm25_rank: int | None = None
    dense_rank: int | None = None


class EmbeddingCache:
    """Stores document embeddings on disk so the corpus is embedded only once.

    `shipped` is a read-only file that comes with the repository, so a fresh
    install or container starts without embedding anything. Entries are keyed by
    model and text, so a changed document is simply embedded again."""

    def __init__(self, path: Path | None, shipped: Path | None = None):
        self.path = path
        self.data: dict[str, list[float]] = {}
        if shipped and shipped.exists():
            with np.load(shipped) as f:
                self.data = dict(zip(f["keys"].tolist(), f["vectors"].tolist()))
        if path and path.exists():
            self.data.update(json.loads(path.read_text(encoding="utf-8")))

    @staticmethod
    def key(model: str, text: str) -> str:
        return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()[:24]

    def save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data), encoding="utf-8")


class Index:
    def __init__(self, chunks: list[Chunk], embedder: Embedder | None = None, cache_path: Path | None = None,
                 keyword_backup: bool = False, shipped: Path | None = None):
        """keyword_backup: when a question cannot be embedded, answer the search
        with BM25 instead of failing. The evaluation leaves this off."""
        self.chunks = chunks
        self.by_id = {c.id: c for c in chunks}
        self.bm25 = BM25([tokenize(c.search_text) for c in chunks])
        self.embedder = embedder
        self.keyword_backup = keyword_backup
        self._embed_down_until = 0.0
        self.vectors: np.ndarray | None = None
        if embedder is not None and chunks:
            self.vectors = self._embed_corpus(embedder, cache_path, shipped)

    def _embed_corpus(self, embedder: Embedder, cache_path: Path | None, shipped: Path | None) -> np.ndarray:
        cache = EmbeddingCache(cache_path, shipped)
        keys = [cache.key(embedder.name, c.search_text) for c in self.chunks]
        missing = [i for i, k in enumerate(keys) if k not in cache.data]
        for start in range(0, len(missing), EMBED_BATCH):
            # Saved after every batch, so a rate limit does not lose finished work.
            batch = missing[start:start + EMBED_BATCH]
            vecs = embedder.embed_documents([self.chunks[i].search_text for i in batch])
            for i, v in zip(batch, vecs):
                cache.data[keys[i]] = [round(float(x), 6) for x in v]
            cache.save()
        mat = np.array([cache.data[k] for k in keys], dtype=np.float32)
        return mat / np.linalg.norm(mat, axis=1, keepdims=True)

    def save_embeddings(self, path: Path) -> None:
        """Write the file that EmbeddingCache reads as `shipped`."""
        keys = [EmbeddingCache.key(self.embedder.name, c.search_text) for c in self.chunks]
        np.savez_compressed(path, keys=np.array(keys), vectors=self.vectors.astype(np.float32))

    @property
    def has_dense(self) -> bool:
        return self.vectors is not None

    @property
    def default_mode(self) -> str:
        # On this corpus embeddings alone beat RRF fusion with BM25 (see
        # eval/report.md), so dense is the default whenever it is available.
        return "dense" if self.has_dense else "bm25"

    def search(self, query: str, k: int = 5, mode: str | None = None, doc_ids: set[str] | None = None,
               pool: int = 40) -> list[Hit]:
        """mode is "bm25", "dense" or "hybrid" (reciprocal rank fusion). The
        default is dense when an embedder is configured, otherwise BM25.
        Hybrid without an embedder is BM25."""
        backup = mode is None and self.keyword_backup
        mode = mode or self.default_mode
        query_vector = None
        if mode in ("dense", "hybrid") and self.has_dense:
            if backup and time.monotonic() < self._embed_down_until:
                mode = "bm25"
            else:
                try:
                    query_vector = self.embedder.embed_query(query)
                except Exception as e:
                    if not backup:
                        raise
                    log.warning("Embedding the question failed (%s). Using keyword search.", type(e).__name__)
                    self._embed_down_until = time.monotonic() + EMBED_COOLDOWN
                    mode = "bm25"
        allowed = np.array([doc_ids is None or c.doc_id in doc_ids for c in self.chunks])
        rankings: dict[str, list[int]] = {}

        if mode in ("bm25", "hybrid"):
            s = self.bm25.scores(tokenize(query))
            s[~allowed] = -1
            order = [i for i in np.argsort(-s) if s[i] > 0][:pool]
            rankings["bm25"] = order
        if query_vector is not None:
            q = query_vector / np.linalg.norm(query_vector)
            s = self.vectors @ q
            s[~allowed] = -2
            rankings["dense"] = [i for i in np.argsort(-s) if allowed[i]][:pool]
        if mode == "dense" and not self.has_dense:
            raise RuntimeError("Dense search needs an embedder (set GEMINI_API_KEY).")

        fused: dict[int, float] = {}
        ranks: dict[int, dict[str, int]] = {}
        for name, order in rankings.items():
            for r, i in enumerate(order):
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + r + 1)
                ranks.setdefault(i, {})[name] = r + 1
        best = sorted(fused, key=lambda i: -fused[i])[:k]
        return [Hit(self.chunks[i], fused[i], ranks[i].get("bm25"), ranks[i].get("dense")) for i in best]
