"""`embed`: store bge-m3 vectors for chunks, resumable and newest first (ticket 10).

Vectors live in `chunk_vectors`, so an embedding batch never writes to `chunks` and never touches its
BM25 index. One batch is one transaction and one multi-row INSERT, so a stop loses at most the batch
in flight. A chunk is skipped when it already has a vector for the same model and chunker version.
`embed` reads one page of about 2,000 pending chunks and walks later pages with a keyset condition, so
it does not sort two million rows for every batch (verification 1, fix 5). On an out-of-memory error
the batch halves; if one chunk still fails on the GPU, the run continues on the CPU. The HNSW index
is built when the run completes.
"""

from __future__ import annotations

import datetime as dt
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import psycopg

from indian_sc_judgments_mcp.search.chunk import CHUNKER_VERSION
from indian_sc_judgments_mcp.search.dense import build_index
from indian_sc_judgments_mcp.search.models import ModelOutOfMemory

_DEFAULT_MODEL = "bge-m3"
_DEFAULT_BATCH = 8
_PAGE_SIZE = 2_000

# (Decision date, path, ordinal): the order the pages walk, newest Judgment first.
Key = tuple[dt.date | None, str, int]


@dataclass
class EmbedReport:
    embedded: int
    pending: int  # chunks without a vector when the run started
    device: str
    batches: int
    seconds: float


def embed_chunks(
    conn: psycopg.Connection,
    *,
    data_home: Path,
    make_model: Callable[[str], object],
    device: str = "cpu",
    model_name: str = _DEFAULT_MODEL,
    batch_size: int = _DEFAULT_BATCH,
    page_size: int = _PAGE_SIZE,
    guard: Callable[[], None] | None = None,
    progress: Callable[[int, int, float, str], None] | None = None,
    since: dt.date | None = None,
) -> EmbedReport:
    """Embed every chunk that has no vector for `model_name` and the current chunker version.

    `since` keeps only Judgments decided on or after that date, so a run can cover the newest slice
    first and continue backward later (ticket 16).
    """
    total = _count(conn, model_name, since)
    model = make_model(device)
    embedded = batches = 0
    started = time.perf_counter()
    page: list[tuple] = []
    position = 0
    after: Key | None = None
    while True:
        if guard:
            guard()
        if position >= len(page):
            page = _page(conn, model_name, after, page_size, since)
            position = 0
            if not page:
                break
        rows = page[position : position + batch_size]
        texts = [text for _chunk_id, text, *_key in rows]
        try:
            vectors = model.encode(texts)  # type: ignore[attr-defined]
        except ModelOutOfMemory:
            if len(texts) > 1:
                batch_size = max(1, len(texts) // 2)
                continue
            if device != "cpu":
                device = "cpu"
                model = make_model("cpu")
                batch_size = 1
                continue
            raise
        _store(conn, [(chunk_id, text) for chunk_id, text, *_key in rows], vectors, model_name)
        position += len(rows)
        after = rows[-1][2:]
        embedded += len(rows)
        batches += 1
        if progress:
            elapsed = max(time.perf_counter() - started, 1e-6)
            progress(embedded, total, embedded / elapsed, device)
    build_index(conn)
    return EmbedReport(embedded, total, device, batches, time.perf_counter() - started)


def pending_texts(
    conn: psycopg.Connection,
    *,
    limit: int = 100,
    model_name: str = _DEFAULT_MODEL,
    since: dt.date | None = None,
) -> list[str]:
    """Texts of the chunks that still need a vector, newest Judgment first."""
    return [text for _id, text, *_key in _page(conn, model_name, None, limit, since)]


def check_parity(
    make_model: Callable[[str], object],
    texts: Sequence[str],
    *,
    threshold: float = 0.001,
) -> float:
    """Compare CPU and GPU vectors. Raise when a pair's cosine score differs by `threshold` or more."""
    if not texts:
        return 0.0
    cpu = make_model("cpu").encode(texts)  # type: ignore[attr-defined]
    gpu = make_model("cuda").encode(texts)  # type: ignore[attr-defined]
    worst = 0.0
    for left, right in zip(cpu, gpu, strict=False):
        difference = 1.0 - _cosine(left, right)
        worst = max(worst, difference)
    if worst >= threshold:
        raise RuntimeError(
            f"CPU and GPU embeddings differ in cosine score by {worst:.4f},"
            f" at or above the {threshold} limit; stopping"
        )
    return worst


def _pending(model_name: str, since: dt.date | None = None) -> tuple[str, list]:
    where = (
        " FROM chunks c JOIN judgments j ON j.path = c.path"
        " LEFT JOIN chunk_vectors v ON v.chunk_id = c.chunk_id"
        " WHERE (v.chunk_id IS NULL OR v.embed_model IS DISTINCT FROM %s"
        " OR v.chunker_version IS DISTINCT FROM %s)"
    )
    params: list = [model_name, CHUNKER_VERSION]
    if since is not None:
        where += " AND j.decision_date >= %s"
        params.append(since)
    return where, params


def _count(conn: psycopg.Connection, model_name: str, since: dt.date | None = None) -> int:
    where, params = _pending(model_name, since)
    return conn.execute("SELECT count(*)" + where, params).fetchone()[0]


def _page(
    conn: psycopg.Connection,
    model_name: str,
    after: Key | None,
    limit: int,
    since: dt.date | None = None,
) -> list[tuple[str, str, dt.date | None, str, int]]:
    """One keyset page of pending chunks, in the embedding order (newest Judgment first)."""
    where, params = _pending(model_name, since)
    if after is not None:
        decided, path, ordinal = after
        if decided is None:
            where += " AND j.decision_date IS NULL AND (c.path > %s OR (c.path = %s AND c.ordinal > %s))"
            params = [*params, path, path, ordinal]
        else:
            where += (
                " AND (j.decision_date < %s OR (j.decision_date = %s AND"
                " (c.path > %s OR (c.path = %s AND c.ordinal > %s)))"
                " OR j.decision_date IS NULL)"
            )
            params = [*params, decided, decided, path, path, ordinal]
    return conn.execute(
        "SELECT c.chunk_id, c.text, j.decision_date, c.path, c.ordinal"
        + where
        + " ORDER BY j.decision_date DESC NULLS LAST, c.path, c.ordinal LIMIT %s",
        [*params, limit],
    ).fetchall()


def _store(
    conn: psycopg.Connection, rows: list[tuple[str, str]], vectors: Sequence[Sequence[float]], model: str
) -> None:
    """One multi-row INSERT for the batch. A wrong-model or old-chunker row is replaced."""
    values = ",".join(["(%s, %s::halfvec, %s, %s)"] * len(rows))
    params: list[object] = []
    for (chunk_id, _text), vector in zip(rows, vectors, strict=False):
        params += [chunk_id, _literal(vector), model, CHUNKER_VERSION]
    with conn.transaction():
        conn.execute(
            "INSERT INTO chunk_vectors (chunk_id, embedding, embed_model, chunker_version)"
            f" VALUES {values}"
            " ON CONFLICT (chunk_id) DO UPDATE SET embedding = EXCLUDED.embedding,"
            " embed_model = EXCLUDED.embed_model, chunker_version = EXCLUDED.chunker_version",
            params,
        )


def _literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(x):.6g}" for x in vector) + "]"


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
