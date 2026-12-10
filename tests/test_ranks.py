"""ranks.py: tie-aware average ranks, Spearman's correlation and a bootstrap interval."""

from __future__ import annotations

import statistics

import pytest

from second_opinion import ranks


def test_average_ranks_shares_tied_positions():
    assert ranks.average_ranks([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]
    assert ranks.average_ranks([5, 5, 5]) == [2.0, 2.0, 2.0]
    assert ranks.average_ranks([3, 1, 2]) == [3.0, 1.0, 2.0]


def test_a_constant_side_has_no_rank_correlation():
    assert ranks.spearman([1, 2, 3, 4, 5], [0.1] * 5) is None
    assert ranks.spearman([0.1] * 5, [1, 2, 3, 4, 5]) is None


def test_a_small_sample_has_no_rank_correlation():
    assert ranks.spearman([1, 2, 3, 4], [1, 2, 3, 4]) is None
    assert ranks.spearman([1, 2, 3, 4, 5], [1, 2, 3]) is None  # mismatched lengths


def test_spearman_on_ties_matches_the_hand_computed_value():
    # Ranks x: [1, 2.5, 2.5, 4, 5]; y: [1, 2, 3, 4, 5]. Pearson over those ranks:
    # 9.5 / (sqrt(9.5) * sqrt(10)) = 0.9747. The tie widens the gap only slightly.
    assert ranks.spearman([1, 2, 2, 4, 5], [10, 20, 30, 40, 50]) == pytest.approx(0.9747, abs=1e-4)


def test_a_perfect_ranking_is_one():
    assert ranks.spearman([1, 2, 3, 4, 5], [10, 20, 30, 40, 50]) == 1.0
    assert ranks.spearman([1, 2, 3, 4, 5], [50, 40, 30, 20, 10]) == -1.0


def test_the_interval_is_repeatable_and_brackets_the_statistic():
    values = [0.1, 0.2, 0.25, 0.4, 0.9, -0.1, 0.3, 0.35, 0.5, 0.45]
    first = ranks.bootstrap_ci(values)
    assert first == ranks.bootstrap_ci(values)  # the seed makes it reproducible
    lo, hi = first
    assert lo <= statistics.median(values) <= hi and lo < hi


def test_a_constant_list_has_a_point_interval_and_an_empty_one_has_none():
    assert ranks.bootstrap_ci([0.2] * 8) == (0.2, 0.2)
    assert ranks.bootstrap_ci([]) is None
    assert ranks.bootstrap_ci([0.3]) == (0.3, 0.3)
