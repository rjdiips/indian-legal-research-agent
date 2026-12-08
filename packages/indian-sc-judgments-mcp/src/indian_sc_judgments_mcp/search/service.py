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
    k: int = 60,
    graph_expansion: bool = False,
    reranker: Reranker | None = None,
) -> SearchResult:
    """Search for Judgments decided strictly before `as_of_date`."""
    timings: dict[str, float] = {}
    if channels is None:
        if not dsn:
            raise ValueError("search_judgments needs `dsn` when no fake channels are given")
        channels = _channels(query, as_of_date, mode, dsn, embed)
        channel_names = channel_names or (
            ("bm25",) if mode == "bm25" else ("bm25", "dense", "exact")
        )
    if channel_names:
        names = list(channel_names)
    elif mode == "bm25" and len(channels) == 1:
        names = ["bm25"]
    else:
        names = [f"channel {i}" for i in range(1, len(channels) + 1)]

    started = time.perf_counter()
    rankings = await asyncio.gather(
        *(_timed(name, channel(), timings) for name, channel in zip(names, channels, strict=False))
    )
    timings["channels"] = time.perf_counter() - started

    started = time.perf_counter()
    fused = fuse_chunks(rankings, k)
    judgments = assemble_judgments(fused)
    timings["fusion"] = time.perf_counter() - started

    if graph_expansion:
        if not dsn:
            raise ValueError("graph expansion needs `dsn`, to read the citation graph")
        started = time.perf_counter()
        judgments = await asyncio.to_thread(_expand_with_connection, dsn, judgments, as_of_date)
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
        timings[name] = time.perf_counter() - started


def _channels(
    query: str,
    as_of_date: dt.date,
    mode: Mode,
    dsn: str,
    embed: Callable[[str], Sequence[float]] | None,
) -> list[Channel]:
    def channel(fn) -> Channel:
        async def run() -> list[ChunkHit]:
            return await asyncio.to_thread(_with_connection, dsn, fn)

        return run

    channels = [channel(lambda conn: bm25.search(conn, query, as_of_date))]
    if mode == "bm25":
        return channels
    if embed is None:
        raise ValueError("hybrid search needs `embed`; use mode='bm25' without a model")

    def dense_channel() -> list[ChunkHit]:
        vector = embed(query)
        return _with_connection(dsn, lambda conn: dense.search(conn, vector, as_of_date))

    async def run_dense() -> list[ChunkHit]:
        return await asyncio.to_thread(dense_channel)

    channels += [
        run_dense,
        channel(lambda conn: exact.search(conn, query, as_of_date)),
    ]
    return channels


def _expand_with_connection(
    dsn: str, judgments: list[JudgmentHit], as_of_date: dt.date
) -> list[JudgmentHit]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        return expansion.expand(conn, judgments, as_of_date)


def _with_connection(dsn: str, fn) -> list[ChunkHit]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        return fn(conn)
