"""Fusion, Judgment ranking and `search_judgments` (ticket 13). The channels are fake here."""

import asyncio
import datetime as dt

from indian_sc_judgments_mcp.search.fusion import fuse_chunks, reciprocal_rank_fusion
from indian_sc_judgments_mcp.search.result import ChunkHit
from indian_sc_judgments_mcp.search.service import assemble_judgments, search_judgments

TODAY = dt.date(2024, 1, 1)


def hit(chunk_id: str, path: str, score: float = 1.0, paragraph: int | None = 1) -> ChunkHit:
    return ChunkHit(chunk_id, path, 1, paragraph, "body", f"text {chunk_id}", TODAY, score)


def test_rrf_on_two_small_rankings():
    scores = reciprocal_rank_fusion([["a", "b"], ["b", "c"]], k=60)

    assert scores["b"] == 1 / 62 + 1 / 61
    assert scores["a"] == 1 / 61
    assert scores["c"] == 1 / 62
    assert list(scores) == ["b", "a", "c"]  # highest score first


def test_fusing_two_channel_rankings_keeps_each_chunk_once():
    fused = fuse_chunks([[hit("a", "A"), hit("b", "B")], [hit("b", "B")]])

    assert [h.chunk_id for h in fused] == ["b", "a"]
    assert len(fused) == 2


def test_a_judgment_ranks_by_its_best_chunk():
    fused = fuse_chunks(
        [
            [hit("a1", "A", 0.1), hit("a2", "A", 0.9)],
            [hit("a2", "A", 0.9)],
            [hit("b1", "B", 0.5)],
        ]
    )

    judgments = assemble_judgments(fused)

    assert [j.path for j in judgments] == ["A", "B"]
    assert judgments[0].chunks[0].chunk_id == "a2"


def test_a_judgment_keeps_at_most_three_chunks():
    fused = fuse_chunks([[hit(f"a{i}", "A") for i in range(5)]])

    assert len(assemble_judgments(fused)[0].chunks) == 3


def test_the_three_channels_run_concurrently():
    live = 0
    peak = 0

    async def slow():
        nonlocal live, peak
        live += 1
        peak = max(peak, live)
        await asyncio.sleep(0.02)
        live -= 1
        return [hit("a", "A")]

    async def main():
        return await search_judgments(
            "query", TODAY, channels=[slow, slow, slow], embed=lambda _q: [0.0]
        )

    asyncio.run(main())

    assert peak == 3


def test_bm25_only_mode_needs_no_embedder():
    async def bm25():
        return [hit("a", "A")]

    result = asyncio.run(search_judgments("query", TODAY, mode="bm25", channels=[bm25]))

    assert [j.path for j in result.judgments] == ["A"]
    assert "bm25" in result.timings


class FakeReranker:
    def score(self, query: str, texts: list[str]) -> list[float]:
        return [0.1 if text == "text a" else 0.9 for text in texts]


def test_search_judgments_reranks_the_pool():
    async def bm25():
        return [hit("a", "A"), hit("b", "B")]

    result = asyncio.run(
        search_judgments("query", TODAY, mode="bm25", channels=[bm25], reranker=FakeReranker())
    )

    assert [j.path for j in result.judgments] == ["B", "A"]
    assert "rerank" in result.timings
