"""`search_judgments`: BM25, dense and exact-match, fused with RRF (ticket 13).

The channels run at the same time. Each channel uses its own Postgres connection, because psycopg's
connection is not thread safe. `mode="bm25"` runs only BM25 and needs no model (PRD G7). A Judgment's
rank comes from its best chunk, and the result keeps up to three of its best chunks.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Literal

import psycopg

from indian_sc_judgments_mcp.search import bm25, dense, exact
from indian_sc_judgments_mcp.search import expand as expansion
from indian_sc_judgments_mcp.search import rerank as reranking
from indian_sc_judgments_mcp.search.fusion import fuse_chunks
from indian_sc_judgments_mcp.search.rerank import Reranker
from indian_sc_judgments_mcp.search.result import ChunkHit, JudgmentHit, SearchResult

Channel = Callable[[], Awaitable[list[ChunkHit]]]
Mode = Literal["bm25", "hybrid"]
_BEST_CHUNKS = 3


async def search_judgments(
    query: str,
    as_of_date: dt.date,
    *,
    mode: Mode = "hybrid",
    dsn: str | None = None,
    embed: Callable[[str], Sequence[float]] | None = None,
    channels: Sequence[Channel] | None = None,
    channel_names: Sequence[str] | None = None,
    limit: int = 50,
    chunk_limit: int | None = None,
    k: int = 60,
    bm25_max_terms: int | None = None,
    graph_expansion: bool = False,
    reranker: Reranker | None = None,
    embedded_only: bool = False,
) -> SearchResult:
    """Search for Judgments decided strictly before `as_of_date`. With `embedded_only`, every
    channel reads only chunks that have a vector, so a comparison sees one Judgment set
    (verification 1, fix 4)."""
    timings: dict[str, float] = {}
    paging = channels is None
    if paging:
        if not dsn:
            raise ValueError("search_judgments needs `dsn` when no fake channels are given")
        channel_names = channel_names or (
            ("bm25",) if mode == "bm25" else ("bm25", "dense", "exact")
        )
        chunks = chunk_limit or max(limit * 4, 200)
        max_chunks = max(chunks, limit * 40)
    if channel_names:
        names = list(channel_names)
    elif mode == "bm25" and len(channels or []) == 1:
        names = ["bm25"]
    else:
        names = [f"channel {i}" for i in range(1, len(channels or []) + 1)]

    while True:
        active = (
            _channels(query, as_of_date, mode, dsn, embed, chunks, bm25_max_terms, embedded_only)  # type: ignore
            if paging
            else channels
        )
        started = time.perf_counter()
        rankings = await asyncio.gather(
            *(_timed(name, channel(), timings) for name, channel in zip(names, active or [], strict=False))
        )
        timings["channels"] = timings.get("channels", 0.0) + (time.perf_counter() - started)

        started = time.perf_counter()
        fused = fuse_chunks(rankings, k)
        judgments = assemble_judgments(fused)
        timings["fusion"] = timings.get("fusion", 0.0) + (time.perf_counter() - started)
        if not paging or len(judgments) >= limit or chunks >= max_chunks:
            break
        chunks *= 2

    if graph_expansion:
        if not dsn:
            raise ValueError("graph expansion needs `dsn`, to read the citation graph")
        started = time.perf_counter()
        judgments = await asyncio.to_thread(
            _expand_with_connection, dsn, judgments, as_of_date, embedded_only
        )
        timings["expansion"] = time.perf_counter() - started
    else:
        judgments = judgments[:limit]

    if reranker is not None:
        started = time.perf_counter()
        judgments = await asyncio.to_thread(reranking.rerank, query, judgments, reranker)
        timings["rerank"] = time.perf_counter() - started
    return SearchResult(judgments[:limit], timings)


def assemble_judgments(hits: Sequence[ChunkHit], limit: int | None = None) -> list[JudgmentHit]:
    """Group fused chunks by Judgment, rank by the best chunk, keep up to three chunks each."""
    grouped: dict[str, list[ChunkHit]] = {}
    for hit in hits:
        grouped.setdefault(hit.path, []).append(hit)
    judgments = [
        JudgmentHit(path, chunks[0].score, tuple(chunks[:_BEST_CHUNKS]))
        for path, chunks in grouped.items()
    ]
    judgments.sort(key=lambda j: (-j.score, j.path))
    return judgments[:limit] if limit else judgments


async def _timed(name: str, work: Awaitable[list[ChunkHit]], timings: dict[str, float]):
    started = time.perf_counter()
    try:
        return await work
    finally:
        timings[name] = timings.get(name, 0.0) + (time.perf_counter() - started)


def _channels(
    query: str,
    as_of_date: dt.date,
    mode: Mode,
    dsn: str,
    embed: Callable[[str], Sequence[float]] | None,
    chunk_limit: int = 200,
    bm25_max_terms: int | None = None,
    embedded_only: bool = False,
) -> list[Channel]:
    def channel(fn) -> Channel:
        async def run() -> list[ChunkHit]:
            return await asyncio.to_thread(_with_connection, dsn, fn)

        return run

    channels = [
        channel(
            lambda conn: bm25.search(
                conn,
                query,
                as_of_date,
                limit=chunk_limit,
                max_terms=bm25_max_terms,
                embedded_only=embedded_only,
            )
        )
    ]
    if mode == "bm25":
        return channels
    if embed is None:
        raise ValueError("hybrid search needs `embed`; use mode='bm25' without a model")

    def dense_channel() -> list[ChunkHit]:
        vector = embed(query)
        return _with_connection(dsn, lambda conn: dense.search(conn, vector, as_of_date, limit=chunk_limit))

    async def run_dense() -> list[ChunkHit]:
        return await asyncio.to_thread(dense_channel)

    channels += [
        run_dense,
        channel(
            lambda conn: exact.search(conn, query, as_of_date, limit=chunk_limit, embedded_only=embedded_only)
        ),
    ]
    return channels


def _expand_with_connection(
    dsn: str, judgments: list[JudgmentHit], as_of_date: dt.date, embedded_only: bool = False
) -> list[JudgmentHit]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        return expansion.expand(conn, judgments, as_of_date, embedded_only=embedded_only)


def _with_connection(dsn: str, fn) -> list[ChunkHit]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        return fn(conn)
