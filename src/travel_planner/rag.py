"""Retrieval over the destination guides with ChromaDB.

Each guide (data/guides/<id>.md) is split on its "## " headings, so one chunk
is one section of one destination (Overview, Highlights, Food, ...). Chunks
carry `destination` and `section` metadata, which lets the agent filter, e.g.
"food in Kochi" searches only Kochi's chunks.

Embeddings: Chroma's default all-MiniLM-L6-v2 (ONNX, runs on CPU, no API key).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import chromadb

from .config import get_settings

COLLECTION = "destination_guides"
STOP = set("a an the and or of to in on at for is are be it this that with from by as what which where when how do i can my we you your near there".split())


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP]


class BM25:
    """Small Okapi BM25, enough for a few hundred chunks."""

    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.tokens = [tokenize(d) for d in docs]
        self.k1, self.b = k1, b
        self.avgdl = sum(map(len, self.tokens)) / max(len(self.tokens), 1)
        df = Counter(t for doc in self.tokens for t in set(doc))
        n = len(self.tokens)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(doc) for doc in self.tokens]

    def scores(self, query: str) -> list[float]:
        q = tokenize(query)
        out = []
        for tf, doc in zip(self.tf, self.tokens):
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(doc) / self.avgdl))
            out.append(s)
        return out


@dataclass
class Chunk:
    id: str
    destination: str
    section: str
    text: str
    distance: float | None = None

    def cite(self) -> str:
        return f"{self.destination}#{self.section.lower().replace(' ', '-')}"


def chunk_guide(path: Path) -> list[Chunk]:
    dest = path.stem
    raw = path.read_text(encoding="utf-8")
    title = raw.splitlines()[0].lstrip("# ").strip()
    parts = re.split(r"^## +", raw, flags=re.M)[1:]
    chunks = []
    for part in parts:
        heading, _, body = part.partition("\n")
        heading = heading.strip()
        body = body.strip()
        if not body:
            continue
        # Prefix the place name so a chunk is self-contained for the embedder
        text = f"{title} - {heading}\n{body}"
        chunks.append(Chunk(id=f"{dest}:{heading.lower().replace(' ', '-')}", destination=dest, section=heading, text=text))
    return chunks


class GuideIndex:
    def __init__(self, persist_dir: Path | None = None, guides_dir: Path | None = None):
        s = get_settings()
        self.guides_dir = guides_dir or s.guides_dir
        self.client = chromadb.PersistentClient(path=str(persist_dir or s.chroma_dir))
        self.col = self.client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
        if self.col.count() == 0:
            self.build()

    def build(self) -> int:
        try:
            self.client.delete_collection(COLLECTION)
        except Exception:
            pass
        self.col = self.client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
        chunks = [c for p in sorted(self.guides_dir.glob("*.md")) for c in chunk_guide(p)]
        self.col.add(
            ids=[c.id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[{"destination": c.destination, "section": c.section} for c in chunks],
        )
        return len(chunks)

    # keyword + hybrid ---------------------------------------------------------
    def _corpus(self) -> list[Chunk]:
        if not hasattr(self, "_chunks"):
            self._chunks = [c for p in sorted(self.guides_dir.glob("*.md")) for c in chunk_guide(p)]
            self._bm25 = BM25([c.text for c in self._chunks])
        return self._chunks

    def keyword_search(self, query: str, k: int = 4, destination: str | None = None, section: str | None = None) -> list[Chunk]:
        chunks = self._corpus()
        scored = [
            (s, c) for s, c in zip(self._bm25.scores(query), chunks)
            if (not destination or c.destination == destination) and (not section or c.section == section)
        ]
        scored.sort(key=lambda x: -x[0])
        return [Chunk(c.id, c.destination, c.section, c.text, round(-s, 4)) for s, c in scored[:k]]

    def hybrid_search(self, query: str, k: int = 4, destination: str | None = None, section: str | None = None,
                      pool: int = 20, rrf_k: int = 60) -> list[Chunk]:
        """Reciprocal-rank fusion of dense and BM25 rankings."""
        dense = self.dense_search(query, pool, destination, section)
        sparse = self.keyword_search(query, pool, destination, section)
        score: dict[str, float] = {}
        by_id: dict[str, Chunk] = {}
        for ranking in (dense, sparse):
            for rank, c in enumerate(ranking):
                score[c.id] = score.get(c.id, 0.0) + 1.0 / (rrf_k + rank + 1)
                by_id.setdefault(c.id, c)
        best = sorted(score, key=lambda i: -score[i])[:k]
        return [by_id[i] for i in best]

    def search(self, query: str, k: int = 4, destination: str | None = None, section: str | None = None,
               mode: str = "hybrid") -> list[Chunk]:
        if mode == "dense":
            return self.dense_search(query, k, destination, section)
        if mode == "keyword":
            return self.keyword_search(query, k, destination, section)
        return self.hybrid_search(query, k, destination, section)

    def dense_search(self, query: str, k: int = 4, destination: str | None = None, section: str | None = None) -> list[Chunk]:
        where: dict | None = None
        conds = []
        if destination:
            conds.append({"destination": destination})
        if section:
            conds.append({"section": section})
        if len(conds) == 1:
            where = conds[0]
        elif conds:
            where = {"$and": conds}
        res = self.col.query(query_texts=[query], n_results=min(k, self.col.count()), where=where)
        out = []
        for cid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
            out.append(Chunk(id=cid, destination=meta["destination"], section=meta["section"], text=doc, distance=round(dist, 4)))
        return out
