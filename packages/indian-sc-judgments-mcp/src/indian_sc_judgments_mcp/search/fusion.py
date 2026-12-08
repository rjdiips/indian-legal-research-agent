"""Reciprocal rank fusion (RRF) and Judgment assembly (tickets 13-14).

RRF needs no weights: each channel's rank contributes `1 / (k + rank)`. A Judgment's rank comes from
its best fused chunk, so the metrics count Judgments, not paragraphs.
"""

from __future__ import annotations

from collections.abc import Sequence

from indian_sc_judgments_mcp.search.result import ChunkHit

K = 60


def reciprocal_rank_fusion(rankings: Sequence[Sequence[str]], k: int = K) -> dict[str, float]:
    """Chunk id -> fused score, highest first. Ties keep the order of first appearance."""
    scores: dict[str, float] = {}
    first: dict[str, int] = {}
    seen = 0
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, 1):
            if chunk_id not in first:
                first[chunk_id] = seen
                seen += 1
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (k + rank)
    ordered = sorted(scores, key=lambda c: (-scores[c], first[c]))
    return {chunk_id: scores[chunk_id] for chunk_id in ordered}


def fuse_chunks(rankings: Sequence[Sequence[ChunkHit]], k: int = K) -> list[ChunkHit]:
    """Fuse chunk rankings. Each chunk appears once, with its first channel's metadata."""
    by_id: dict[str, ChunkHit] = {}
    for ranking in rankings:
        for hit in ranking:
            by_id.setdefault(hit.chunk_id, hit)
    scores = reciprocal_rank_fusion([[h.chunk_id for h in ranking] for ranking in rankings], k)
    return [
        ChunkHit(
            hit.chunk_id,
            hit.path,
            hit.opinion,
            hit.paragraph,
            hit.section,
            hit.text,
            hit.decision_date,
            scores[chunk_id],
        )
        for chunk_id, hit in ((c, by_id[c]) for c in scores)
    ]
