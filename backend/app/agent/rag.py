"""
Retrieval-Augmented Generation for the RTTS Copilot.

Grounds the agent in a curated knowledge base of RTTS operating procedure and
the published H08344 ratings, retrieved by semantic similarity and injected into
the LLM context before it reasons.

Degrades gracefully so the demo always runs:

    Embeddings : Ollama (nomic-embed-text, on-prem/private) if OLLAMA_BASE_URL is
                 set; else a deterministic local hashing embedder (no deps, no net).
    Vector store: pgvector (Postgres) if PGVECTOR_DSN is set and psycopg is
                 installed; else an in-memory cosine store.

The pgvector path is the production/privacy story (reuse the operator's own
Postgres); the fallbacks keep it runnable on a laptop and in CI.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from collections import Counter

import numpy as np

from ..physics.datasheet import catalog

_TOKEN_RE = re.compile(r"[a-z0-9]+")
# lightweight unit-synonym normalization so "7 inch" ≈ "7.0 in"
_NORM = {"inch": "in", "inches": "in", "psi": "psi", "lbs": "lb", "lbf": "lb"}
# generic-English stopwords: they only add hashing-collision noise
_STOP = set(
    "a an the is are was were be to of for on in and or how do does did what why "
    "when which that this my your it its as with at from can could should would "
    "i we you me".split()
)


# --------------------------------------------------------------------------- #
# Embeddings
# --------------------------------------------------------------------------- #
class _HashingEmbedder:
    """Deterministic IDF-weighted signed-hashing embedder (unigram+bigram).
    Lexical, offline, zero-dependency — the fallback when no embedding model is
    configured. IDF weighting down-weights corpus-common tokens so a rare, load-
    bearing term (e.g. a casing size) dominates the match instead of being
    drowned by frequent words like "rating" or "casing"."""

    backend = "hashing"

    def __init__(self, dim: int = 256):
        self.dim = dim
        self._idf: dict[str, float] = {}
        self._default_idf = 1.0

    def _tokens(self, text: str) -> list[str]:
        raw = [_NORM.get(t, t) for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP]
        # decimals like "7.0" are already split by the regex → "7","0"
        return raw + [f"{a}_{b}" for a, b in zip(raw, raw[1:])]

    def fit(self, texts: list[str]) -> "_HashingEmbedder":
        n = len(texts) or 1
        df: Counter = Counter()
        for text in texts:
            df.update(set(self._tokens(text)))
        self._idf = {tok: math.log((n + 1) / (c + 1)) + 1.0 for tok, c in df.items()}
        self._default_idf = math.log(n + 1) + 1.0  # unseen query token = maximally rare
        return self

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            for tok in self._tokens(text):
                w = self._idf.get(tok, self._default_idf)
                d = hashlib.md5(tok.encode()).digest()
                idx = int.from_bytes(d[:4], "little") % self.dim
                out[i, idx] += w if d[4] & 1 else -w
            n = np.linalg.norm(out[i])
            if n:
                out[i] /= n
        return out


class _OllamaEmbedder:
    """On-prem embeddings via Ollama's OpenAI-compatible endpoint (privacy: no
    data leaves the host)."""

    backend = "ollama"

    def __init__(self, base_url: str, model: str):
        from openai import OpenAI

        self.model = model
        self._client = OpenAI(base_url=base_url, api_key="ollama")
        # probe dimension once
        self.dim = len(self.embed(["dimension probe"])[0])

    def fit(self, texts: list[str]) -> "_OllamaEmbedder":
        return self  # semantic embeddings need no corpus statistics

    def embed(self, texts: list[str]) -> np.ndarray:
        resp = self._client.embeddings.create(model=self.model, input=texts)
        vecs = np.array([d.embedding for d in resp.data], dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        return vecs / np.where(norms == 0, 1, norms)


def _make_embedder():
    base = os.environ.get("OLLAMA_BASE_URL")
    if base:
        model = os.environ.get("OLLAMA_EMBED_MODEL", "nomic-embed-text")
        try:
            return _OllamaEmbedder(base, model)
        except Exception:
            pass  # Ollama unreachable -> fall back
    return _HashingEmbedder()


# --------------------------------------------------------------------------- #
# Vector stores
# --------------------------------------------------------------------------- #
class _MemoryStore:
    backend = "memory"

    def __init__(self, dim: int):
        self.dim = dim
        self._ids: list[str] = []
        self._src: list[str] = []
        self._txt: list[str] = []
        self._mat = np.zeros((0, dim), dtype=np.float32)

    def upsert(self, rows: list[tuple[str, str, str]], emb: np.ndarray) -> None:
        self._ids = [r[0] for r in rows]
        self._src = [r[1] for r in rows]
        self._txt = [r[2] for r in rows]
        self._mat = emb

    def query(self, qvec: np.ndarray, k: int) -> list[dict]:
        if len(self._mat) == 0:
            return []
        scores = self._mat @ qvec  # rows are L2-normalized -> cosine
        top = np.argsort(scores)[::-1][:k]
        return [{"id": self._ids[i], "source": self._src[i],
                 "content": self._txt[i], "score": float(scores[i])} for i in top]


class _PgVectorStore:
    """pgvector-backed store. Rebuilt on startup (small corpus) so the embedding
    dimension always matches the active embedder."""

    backend = "pgvector"

    def __init__(self, dsn: str, dim: int):
        import psycopg

        self.dim = dim
        self._conn = psycopg.connect(dsn, autocommit=True)
        with self._conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
            cur.execute("DROP TABLE IF EXISTS rtts_kb")
            cur.execute(
                f"CREATE TABLE rtts_kb (id text PRIMARY KEY, source text, "
                f"content text, embedding vector({dim}))"
            )

    @staticmethod
    def _vec_literal(v: np.ndarray) -> str:
        return "[" + ",".join(f"{x:.6f}" for x in v) + "]"

    def upsert(self, rows: list[tuple[str, str, str]], emb: np.ndarray) -> None:
        with self._conn.cursor() as cur:
            for (rid, src, txt), vec in zip(rows, emb):
                cur.execute(
                    "INSERT INTO rtts_kb (id, source, content, embedding) "
                    "VALUES (%s, %s, %s, %s::vector) ON CONFLICT (id) DO UPDATE "
                    "SET content = EXCLUDED.content, embedding = EXCLUDED.embedding",
                    (rid, src, txt, self._vec_literal(vec)),
                )

    def query(self, qvec: np.ndarray, k: int) -> list[dict]:
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT id, source, content, 1 - (embedding <=> %s::vector) AS score "
                "FROM rtts_kb ORDER BY embedding <=> %s::vector LIMIT %s",
                (self._vec_literal(qvec), self._vec_literal(qvec), k),
            )
            return [{"id": r[0], "source": r[1], "content": r[2], "score": float(r[3])}
                    for r in cur.fetchall()]


def _make_store(dim: int):
    dsn = os.environ.get("PGVECTOR_DSN") or os.environ.get("DATABASE_URL")
    if dsn:
        try:
            return _PgVectorStore(dsn, dim)
        except Exception:
            pass  # psycopg missing / DB unreachable -> in-memory
    return _MemoryStore(dim)


# --------------------------------------------------------------------------- #
# Corpus
# --------------------------------------------------------------------------- #
def _corpus() -> list[tuple[str, str, str]]:
    """(id, source, content) chunks. Procedure facts are curated; rating chunks
    are generated from the live YANKCO catalog so numbers can't drift."""
    proc = [
        ("proc.set_sequence", "YANKCO operating procedure",
         "To set the YANKCO packer: apply at least 3 right-hand rotations to release "
         "the J-slot, then slack off string weight to energize the compression "
         "element and drive the slips into the casing wall."),
        ("proc.equalize", "YANKCO operating procedure",
         "Always equalize pressure across the packer element before unsetting. "
         "Unsetting under differential can damage the element and swab the well."),
        ("proc.holddown", "YANKCO operating procedure",
         "A positive differential (below-packer pressure higher than above) pushes "
         "the tool up the hole. Mechanical slips plus the hydraulic holddown resist "
         "this pump-up force; if the hold margin goes negative there is pump-up risk."),
        ("proc.seal", "YANKCO operating procedure",
         "The element is self-energizing: seal contact stress equals slack-off "
         "pre-compression plus the applied differential. Insufficient set weight for "
         "the differential shows as a low or negative seal margin (SEAL_LOSS)."),
        ("proc.lubinski", "Lubinski tubing mechanics",
         "Tubing length/force change on the packer is the sum of four Lubinski "
         "effects: piston, helical buckling, ballooning, and temperature. Buckling "
         "occurs below the neutral point when the fictitious force is compressive."),
        ("proc.alarms", "Twin alarm reference",
         "Alarm codes: OVERPRESSURE (differential exceeds max working pressure), "
         "SEAL_LOSS (element not sealing the differential), PUMP_UP_RISK (hold "
         "margin negative), TUBING_OVERLOAD (axial load exceeds tensile rating), "
         "BUCKLING (helical buckling below the neutral point)."),
        ("proc.temperature", "Well thermodynamics",
         "Cold-fluid injection cools the tubing below the geothermal profile, "
         "contracting the string (temperature effect) and adding tensile load at "
         "the packer; shut-in lets it recover toward bottomhole static temperature."),
    ]
    ratings = []
    for s in catalog():
        ratings.append((
            f"spec.{s['id_key']}", "YANKCO engineering envelope",
            f"YANKCO packer for {s['casing_size_in']} in casing "
            f"({s['casing_weight']} lb/ft): body OD {s['packer_od_in']} in, "
            f"through-bore {s['packer_id_in']} in, tensile rating "
            f"{s['tensile_rating_lb']:.0f} lb, max working pressure "
            f"{s['max_working_pressure_psi']:.0f} psi.",
        ))
    return proc + ratings


# --------------------------------------------------------------------------- #
# Knowledge base
# --------------------------------------------------------------------------- #
class KnowledgeBase:
    """Embeds the corpus into a vector store at startup and retrieves the most
    relevant chunks for a query."""

    def __init__(self):
        self.embedder = _make_embedder()
        rows = _corpus()
        self.embedder.fit([r[2] for r in rows])       # IDF stats (no-op for semantic)
        self.store = _make_store(self.embedder.dim)
        self.store.upsert(rows, self.embedder.embed([r[2] for r in rows]))
        self.n_chunks = len(rows)

    @property
    def backend(self) -> str:
        return f"{self.store.backend}+{self.embedder.backend}"

    def retrieve(self, query: str, k: int = 3) -> list[dict]:
        qvec = self.embedder.embed([query])[0]
        return self.store.query(qvec, k)

    def context_block(self, query: str, k: int = 3) -> tuple[str, list[dict]]:
        """Returns (prompt_context, sources) for injection into the LLM."""
        hits = self.retrieve(query, k)
        if not hits:
            return "", []
        lines = [f"- ({h['source']}) {h['content']}" for h in hits]
        block = "RELEVANT KNOWLEDGE BASE CONTEXT:\n" + "\n".join(lines)
        sources = [{"id": h["id"], "source": h["source"],
                    "score": round(h["score"], 3)} for h in hits]
        return block, sources
