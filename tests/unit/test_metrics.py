"""Retrieval metrics, hand-computed (ticket 15)."""

import math

from legal_agent.eval.metrics import (
    bootstrap_ci,
    mrr,
    ndcg_at_k,
    paired_bootstrap,
    recall_at_k,
)


def test_recall_at_50_is_the_share_of_the_gold_set_in_the_top_50():
    ranked = ["x", "a", "y", "b", "z"]
    gold = {"a", "b", "c"}

    assert recall_at_k(ranked, gold, 50) == 2 / 3


def test_recall_at_k_stops_at_k():
    assert recall_at_k(["a", "b", "c"], {"c"}, 2) == 0.0
    assert recall_at_k(["a", "b", "c"], {"c"}, 3) == 1.0


def test_ndcg_at_10_uses_binary_relevance():
    # one gold found second: 1 / log2(3), ideal 1.
    assert ndcg_at_k(["a", "b"], {"b"}, 10) == 1 / math.log2(3)


def test_ndcg_at_10_with_three_gold_judgments():
    ranked = ["a", "b", "c"]
    gold = {"b", "c", "d"}
    dcg = 1 / math.log2(3) + 1 / math.log2(4)
    ideal = 1 + 1 / math.log2(3) + 1 / math.log2(4)

    assert ndcg_at_k(ranked, gold, 10) == dcg / ideal


def test_ndcg_at_10_is_zero_without_a_gold_judgment_in_the_ranking():
    assert ndcg_at_k(["a", "b"], {"c"}, 10) == 0.0


def test_mrr_is_the_reciprocal_rank_of_the_first_gold_judgment():
    assert mrr(["a", "b", "c"], {"c"}) == 1 / 3
    assert mrr(["a"], {"b"}) == 0.0


def test_bootstrap_interval_of_constant_values_is_the_value():
    assert bootstrap_ci([0.5] * 20) == (0.5, 0.5)


def test_bootstrap_interval_is_a_fixed_percentile_band():
    values = [0.0] * 20 + [1.0] * 20

    low, high = bootstrap_ci(values, resamples=1_000, seed=7)

    assert 0.2 < low < 0.5 and 0.5 < high < 0.8 and low < high


def test_paired_bootstrap_is_the_interval_of_the_mean_difference():
    low, high = paired_bootstrap([0.3] * 10, [0.1] * 10)

    assert math.isclose(low, 0.2) and math.isclose(high, 0.2)
