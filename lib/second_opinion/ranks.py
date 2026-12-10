"""Tie-aware ranks and the intervals a ranking report needs, over plain lists of numbers.

Pure functions: no network, no file I/O, no printing.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Callable

MIN_SAMPLE = 5  # a correlation over fewer pairs turns on one or two observations
REPS = 2000
SEED = 0


def average_ranks(values: list[float]) -> list[float]:
    """1-based ranks, with tied values sharing the mean of the positions they span.

    ``[10, 20, 20, 30]`` ranks as ``[1, 2.5, 2.5, 4]``: two values tied for second and third
    share 2.5, so neither is silently treated as better than the other.
    """
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        shared = (i + j) / 2 + 1
        for k in range(i, j + 1):
            out[order[k]] = shared
        i = j + 1
    return out


def _pearson(x: list[float], y: list[float]) -> float:
    mx, my = statistics.fmean(x), statistics.fmean(y)
    num = sum((a - mx) * (b - my) for a, b in zip(x, y))
    dx = sum((a - mx) ** 2 for a in x) ** 0.5
    dy = sum((b - my) ** 2 for b in y) ** 0.5
    return num / (dx * dy)


def spearman(x: list[float], y: list[float]) -> float | None:
    """Spearman's rank correlation on tie-aware average ranks, or None when it is undefined.

    Undefined when fewer than ``MIN_SAMPLE`` pairs are given, or when either side has no spread
    at all (every value identical): a constant column has no ranking, so a correlation against
    it is not zero, it is unknown.
    """
    if len(x) != len(y) or len(x) < MIN_SAMPLE:
        return None
    if len(set(x)) < 2 or len(set(y)) < 2:
        return None
    return round(_pearson(average_ranks(x), average_ranks(y)), 4)


def bootstrap_ci(values: list[float], statistic: Callable[[list[float]], float] = statistics.median,
                 reps: int = REPS, seed: int = SEED) -> tuple[float, float] | None:
    """A 95% percentile interval for ``statistic`` over resamples of ``values``.

    ``seed`` makes the interval repeatable, so a report is reproducible and a test can pin it.
    Returns None for an empty list.
    """
    if not values:
        return None
    if len(values) == 1:
        point = round(float(values[0]), 4)
        return (point, point)
    rng = random.Random(seed)
    n = len(values)
    draws = sorted(statistic([values[rng.randrange(n)] for _ in range(n)]) for _ in range(reps))
    lo = draws[int(round(0.025 * (reps - 1)))]
    hi = draws[int(round(0.975 * (reps - 1)))]
    return (round(float(lo), 4), round(float(hi), 4))
