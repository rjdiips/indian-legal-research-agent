"""Retrieval metrics: recall@50, nDCG@10, MRR, and their bootstrap intervals (ticket 15).

Pure: rankings and Gold sets in, numbers out. Gold relevance is binary. The intervals resample cases
with replacement, so each interval is about a population of cases, not one query.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

RESAMPLES = 1_000
SEED = 20261207


def recall_at_k(ranked: Sequence[str], gold: set[str], k: int = 50) -> float:
    """The share of the Gold set in the top `k`."""
    return len(set(ranked[:k]) & gold) / len(gold) if gold else 0.0


def ndcg_at_k(ranked: Sequence[str], gold: set[str], k: int = 10) -> float:
    """Discounted gain with binary relevance, divided by the ideal ranking of the Gold set."""
    dcg = sum(1 / math.log2(rank + 1) for rank, path in enumerate(ranked[:k], 1) if path in gold)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(len(gold), k) + 1))
    return dcg / ideal if ideal else 0.0


def mrr(ranked: Sequence[str], gold: set[str]) -> float:
    """The reciprocal rank of the first Gold Judgment."""
    return next((1 / rank for rank, path in enumerate(ranked, 1) if path in gold), 0.0)


def bootstrap_ci(
    values: Sequence[float],
    *,
    resamples: int = RESAMPLES,
    seed: int = SEED,
    confidence: float = 0.95,
) -> tuple[float, float]:
    """The percentile interval of the mean of `values`, by resampling cases."""
    if not values:
        return (0.0, 0.0)
    sample = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    means = np.array(
        [sample[rng.integers(0, len(sample), len(sample))].mean() for _ in range(resamples)]
    )
    tail = (1 - confidence) / 2
    return (float(np.quantile(means, tail)), float(np.quantile(means, 1 - tail)))


def paired_bootstrap(
    wins: Sequence[float],
    losses: Sequence[float],
    *,
    resamples: int = RESAMPLES,
    seed: int = SEED,
    confidence: float = 0.95,
) -> tuple[float, float]:
    """The interval of the mean paired gain (`wins - losses`) over the same cases."""
    if len(wins) != len(losses):
        raise ValueError(f"{len(wins)} gains against {len(losses)} cases")
    return bootstrap_ci(
        [a - b for a, b in zip(wins, losses, strict=True)],
        resamples=resamples,
        seed=seed,
        confidence=confidence,
    )
