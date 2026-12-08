"""Rerank the top Judgments with `bge-reranker-v2-m3` (ticket 14).

The reranker is a port: `score(query, texts)` returns one score for each (query, chunk) pair. A
Judgment's best chunk score ranks the Judgment. At most three chunks per Judgment go to the model,
and the production model truncates each pair to 512 tokens.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from indian_sc_judgments_mcp.search.result import JudgmentHit

MAX_CHUNKS = 3


@runtime_checkable
class Reranker(Protocol):
    def score(self, query: str, texts: Sequence[str]) -> list[float]: ...


def rerank(
    query: str,
    judgments: Sequence[JudgmentHit],
    reranker: Reranker,
    *,
    max_chunks: int = MAX_CHUNKS,
) -> list[JudgmentHit]:
    """Reorder Judgments by the best reranker score of their chunks, keeping the best chunk first."""
    texts = [chunk.text for judgment in judgments for chunk in judgment.chunks[:max_chunks]]
    scores = list(reranker.score(query, texts))
    if len(scores) != len(texts):
        raise ValueError(f"reranker returned {len(scores)} scores for {len(texts)} pairs")
    ranked: list[JudgmentHit] = []
    position = 0
    for judgment in judgments:
        chosen = judgment.chunks[:max_chunks]
        pairs = list(zip(chosen, scores[position : position + len(chosen)], strict=False))
        position += len(chosen)
        pairs.sort(key=lambda pair: (-pair[1], pair[0].chunk_id))
        if pairs:
            ranked.append(JudgmentHit(judgment.path, float(pairs[0][1]), tuple(c for c, _ in pairs)))
        else:
            ranked.append(judgment)
    ranked.sort(key=lambda j: (-j.score, j.path))
    return ranked
