"""Reranking (ticket 14): the reranker is a port, and the fake model shows the ordering rules."""

import datetime as dt

from indian_sc_judgments_mcp.search.rerank import rerank
from indian_sc_judgments_mcp.search.result import ChunkHit
from indian_sc_judgments_mcp.search.service import JudgmentHit

TODAY = dt.date(2024, 1, 1)


def hit(chunk_id: str, path: str) -> ChunkHit:
    return ChunkHit(chunk_id, path, 1, 1, "body", chunk_id, TODAY, 1.0)


def judgment(path: str, *chunks: str) -> JudgmentHit:
    return JudgmentHit(path, 1.0, tuple(hit(c, path) for c in chunks))


class FakeReranker:
    def __init__(self, scores: dict[str, float]) -> None:
        self.scores, self.seen = scores, []

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.seen = texts
        return [self.scores[text] for text in texts]


def test_the_best_chunk_score_ranks_the_judgment():
    fake = FakeReranker({"a1": 0.1, "a2": 0.9, "b1": 0.5})

    ranked = rerank("query", [judgment("A", "a1", "a2"), judgment("B", "b1")], fake)

    assert [j.path for j in ranked] == ["A", "B"]
    assert ranked[0].chunks[0].chunk_id == "a2"


def test_at_most_three_chunks_per_judgment_go_to_the_model():
    fake = FakeReranker({f"a{i}": i for i in range(5)})

    rerank("query", [judgment("A", *[f"a{i}" for i in range(5)])], fake)

    assert len(fake.seen) == 3
