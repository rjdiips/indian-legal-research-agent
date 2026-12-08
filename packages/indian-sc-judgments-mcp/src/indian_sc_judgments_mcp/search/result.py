"""One chunk result from a search channel (tickets 09, 11, 12)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkHit:
    chunk_id: str
    path: str
    opinion: int
    paragraph: int | None
    section: str
    text: str
    decision_date: dt.date | None
    score: float


@dataclass(frozen=True)
class JudgmentHit:
    path: str
    score: float
    chunks: tuple[ChunkHit, ...]


@dataclass
class SearchResult:
    judgments: list[JudgmentHit]
    timings: dict[str, float]
