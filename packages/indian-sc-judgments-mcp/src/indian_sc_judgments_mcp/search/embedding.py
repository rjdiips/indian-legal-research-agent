"""`embed`: store bge-m3 vectors for chunks, resumable and newest first (ticket 10).

One batch is one transaction, so a stop loses at most the batch in flight. A chunk is skipped when
it already has a vector for the same model and chunker version. On an out-of-memory error the batch
halves; if one chunk still fails on the GPU, the run continues on the CPU. The HNSW index is built
when the run completes.
"""

from __future__ import annotations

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
    guard: Callable[[], None] | None = None,
    progress: Callable[[int, int, float, str], None] | None = None,
) -> EmbedReport:
    """Embed every chunk that has no vector for `model_name` and the current chunker version."""
    total = _count(conn, model_name)
    model = make_model(device)
    embedded = batches = 0
    started = time.perf_counter()
    while True:
        if guard:
            guard()
        rows = _batch(conn, model_name, batch_size)
        if not rows:
            break
        texts = [text for _chunk_id, text in rows]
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
        _store(conn, rows, vectors, model_name)
        embedded += len(rows)
        batches += 1
        if progress:
            elapsed = max(time.perf_counter() - started, 1e-6)
            progress(embedded, total, embedded / elapsed, device)
    build_index(conn)
    return EmbedReport(embedded, total, device, batches, time.perf_counter() - started)


def pending_texts(
    conn: psycopg.Connection, *, limit: int = 100, model_name: str = _DEFAULT_MODEL
) -> list[str]:
    """Texts of the chunks that still need a vector, newest Judgment first."""
    return [text for _id, text in _batch(conn, model_name, limit)]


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


def _pending(model_name: str) -> tuple[str, list]:
    return (
        " FROM chunks c JOIN judgments j ON j.path = c.path"
        " WHERE (c.embedding IS NULL OR c.embed_model IS DISTINCT FROM %s"
        " OR c.chunker_version IS DISTINCT FROM %s)",
        [model_name, CHUNKER_VERSION],
    )


def _count(conn: psycopg.Connection, model_name: str) -> int:
    where, params = _pending(model_name)
    return conn.execute("SELECT count(*)" + where, params).fetchone()[0]


def _batch(conn: psycopg.Connection, model_name: str, limit: int) -> list[tuple[str, str]]:
    where, params = _pending(model_name)
    return conn.execute(
        "SELECT c.chunk_id, c.text" + where + " ORDER BY j.decision_date DESC NULLS LAST,"
        " c.path, c.ordinal LIMIT %s",
        [*params, limit],
    ).fetchall()


def _store(
    conn: psycopg.Connection, rows: list[tuple[str, str]], vectors: Sequence[Sequence[float]], model: str
) -> None:
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            "UPDATE chunks SET embedding = %s::halfvec, embed_model = %s WHERE chunk_id = %s",
            [
                (_literal(vector), model, chunk_id)
                for (chunk_id, _text), vector in zip(rows, vectors, strict=False)
            ],
        )


def _literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(x):.6g}" for x in vector) + "]"


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
