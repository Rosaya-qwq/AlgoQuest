"""CF public seed/geometric-mean/damping/inflation algorithm.

Reference: https://codeforces.com/blog/entry/20762 . Rating changes are integers
but are deliberately not forced to have a zero sum. Absolute AQ Perf is separate.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

from bot.services.rating import EloConfig, RatedPerformance, RatingChange, _expected_score, _finite, _identifier, _integer


def _trunc_div(value: int, divisor: int) -> int:
    return (abs(value) // divisor) * (-1 if value < 0 else 1)


def calculate(participants: Sequence[RatedPerformance], config: EloConfig) -> dict[str, RatingChange]:
    ordered = list(participants)
    ids, keys = set(), {}
    for p in ordered:
        _identifier(p.user_id, "user_id")
        if p.user_id in ids:
            raise ValueError("duplicate user_id")
        ids.add(p.user_id)
        for name in ("rating", "performance", "solved"):
            _integer(getattr(p, name), name)
        if p.solved < 0:
            raise ValueError("solved must be non-negative")
        penalty = _finite(p.penalty_seconds, "penalty_seconds") if p.solved else 0
        last = _finite(p.last_accepted_seconds, "last_accepted_seconds") if p.solved else 0
        if penalty < 0 or last < 0:
            raise ValueError("penalty and last AC time must be non-negative")
        keys[p.user_id] = (-p.solved, penalty, last)
    ordered.sort(key=lambda p: (keys[p.user_id], p.user_id))
    n, ranks, start = len(ordered), {}, 0
    while start < n:
        end = start + 1
        while end < n and keys[ordered[end].user_id] == keys[ordered[start].user_id]:
            end += 1
        for p in ordered[start:end]:
            ranks[p.user_id] = end
        start = end
    raw, deltas, seeds = {}, {}, {}
    for p in ordered:
        opponents = [q for q in ordered if q.user_id != p.user_id]

        def seed(rating):
            return 1 + math.fsum(_expected_score(q.rating, rating, config.scale) for q in opponents)

        expected = seed(p.rating)
        seeds[p.user_id] = expected
        target = math.sqrt(ranks[p.user_id] * expected)
        if n < 2 or abs(target - expected) < 1e-12:
            target_rating = p.rating
        else:
            left = min(q.rating for q in ordered) - 10000
            right = max(q.rating for q in ordered) + 10000
            while right - left > 1:
                middle = (left + right) // 2
                if seed(middle) < target:
                    right = middle
                else:
                    left = middle
            target_rating = left
        raw[p.user_id] = (target_rating - p.rating) * config.damping
        deltas[p.user_id] = int(raw[p.user_id])
    correction = 0
    if n > 1:
        correction = _trunc_div(-sum(deltas.values()), n) - 1
        for uid in deltas:
            deltas[uid] += correction
        top_count = min(n, 4 * round(math.sqrt(n)))
        top = sorted(ordered, key=lambda p: (-p.rating, p.user_id))[:top_count]
        second = min(0, max(-10, _trunc_div(-sum(deltas[p.user_id] for p in top), top_count)))
        correction += second
        for uid in deltas:
            deltas[uid] += second
    return {p.user_id: RatingChange(
        user_id=p.user_id, old_rating=p.rating, performance=p.performance,
        solved=p.solved, penalty_seconds=keys[p.user_id][1],
        raw_delta=raw[p.user_id] + correction, delta=deltas[p.user_id],
        new_rating=p.rating + deltas[p.user_id], last_accepted_seconds=keys[p.user_id][2],
        expected_rank=seeds[p.user_id], actual_rank=ranks[p.user_id],
    ) for p in ordered}
