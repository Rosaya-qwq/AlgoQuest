"""Absolute Performance updates with a bounded ACM rank bonus for Contest/Duel.

No bot framework, files, environment, network or practice statistics are involved.
Ratings, Performance and committed deltas are integers. Intermediate calculations
retain float precision. Penalties are seconds and only accepted tasks contribute.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import math


def _finite(value: float, name: str) -> float:
    try:
        valid = not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def _identifier(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _integer(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    _finite(value, name)


@dataclass(frozen=True)
class PerformanceConfig:
    scale: float = 400.0
    smoothing: float = 0.5

    def __post_init__(self) -> None:
        if _finite(self.scale, "scale") <= 0:
            raise ValueError("scale must be positive")
        if _finite(self.smoothing, "smoothing") <= 0:
            raise ValueError("smoothing must be positive")


@dataclass(frozen=True)
class RatingConfig:
    minimum_weight: float = 0.2
    maximum_weight: float = 0.6
    gap_scale: float = 2800.0
    rank_bonus_limit: int = 300
    rank_bonus_prior: float = 4.0

    def __post_init__(self) -> None:
        low = _finite(self.minimum_weight, "minimum_weight")
        high = _finite(self.maximum_weight, "maximum_weight")
        if not 0.2 <= low <= high <= 0.6:
            raise ValueError("weights must satisfy 0.2 <= minimum <= maximum <= 0.6")
        if _finite(self.gap_scale, "gap_scale") <= 0:
            raise ValueError("gap_scale must be positive")
        _integer(self.rank_bonus_limit, "rank_bonus_limit")
        if not 0 <= self.rank_bonus_limit <= 300:
            raise ValueError("rank_bonus_limit must be between 0 and 300")
        if _finite(self.rank_bonus_prior, "rank_bonus_prior") <= 0:
            raise ValueError("rank_bonus_prior must be positive")


@dataclass(frozen=True)
class ContestProblem:
    problem_id: str
    difficulty: int


@dataclass(frozen=True)
class ProblemResult:
    accepted: bool = False
    # Failed-task time/count is ignored, even when a bridge supplies it.
    # An AC penalty is required only when deriving standings, not absolute Perf.
    penalty_seconds: float | None = None
    accepted_at_seconds: float | None = None


@dataclass(frozen=True)
class ContestStanding:
    solved: int
    penalty_seconds: float
    last_accepted_seconds: float = 0


@dataclass(frozen=True)
class Contestant:
    user_id: str
    rating: int
    results: Mapping[str, ProblemResult] = field(default_factory=dict)


@dataclass(frozen=True)
class RatedPerformance:
    user_id: str
    rating: int
    performance: int
    solved: int
    penalty_seconds: float
    last_accepted_seconds: float = 0


@dataclass(frozen=True)
class RatingChange:
    user_id: str
    old_rating: int
    performance: int
    solved: int
    penalty_seconds: float
    raw_delta: float
    delta: int
    new_rating: int
    last_accepted_seconds: float = 0
    actual_rank: int = 1
    weight: float = 0.2
    performance_delta: int = 0
    rank_bonus: int = 0
    raw_performance_delta: float = 0
    raw_rank_bonus: float = 0


def _expected_score(first: float, second: float, scale: float) -> float:
    """Stable base-10 Elo logistic, including extreme rating differences."""
    exponent = ((second - first) / scale) * math.log(10.0)
    if exponent >= 0:
        value = math.exp(-exponent)
        return value / (1.0 + value)
    value = math.exp(exponent)
    return 1.0 / (1.0 + value)


def _problems(problems: Sequence[ContestProblem]) -> tuple[ContestProblem, ...]:
    if not problems:
        raise ValueError("at least one problem is required")
    ids: set[str] = set()
    for problem in problems:
        _identifier(problem.problem_id, "problem_id")
        if problem.problem_id in ids:
            raise ValueError("duplicate problem_id")
        ids.add(problem.problem_id)
        _integer(problem.difficulty, "difficulty")
    return tuple(sorted(problems, key=lambda problem: problem.problem_id))


def _accepted(
    problems: Sequence[ContestProblem], results: Mapping[str, ProblemResult],
) -> list[tuple[ContestProblem, ProblemResult]]:
    if set(results) - {p.problem_id for p in problems}:
        raise ValueError("results contain an unassigned problem")
    accepted = []
    for problem in problems:
        result = results.get(problem.problem_id, ProblemResult())
        if not isinstance(result, ProblemResult) or not isinstance(result.accepted, bool):
            raise ValueError("each result must have a boolean accepted flag")
        if result.accepted:
            accepted.append((problem, result))
    return accepted


def _performance(
    problems: Sequence[ContestProblem], accepted: Sequence[tuple[ContestProblem, ProblemResult]],
    config: PerformanceConfig,
) -> int:
    minimum = min(p.difficulty for p in problems)
    weights = {p.problem_id: 1 + (p.difficulty - minimum) / config.scale for p in problems}
    total = math.fsum(weights.values())
    if not math.isfinite(total):
        raise ValueError("difficulty spread is too large")
    fraction = math.fsum(weights[p.problem_id] for p, _ in accepted) / total
    pseudo_fraction = config.smoothing / len(problems)
    target = (fraction + pseudo_fraction) / (1 + 2 * pseudo_fraction)
    if not 0 < target < 1:
        raise ValueError("smoothing is too small or large for numerical precision")
    offset = config.scale * (math.log10(target) - math.log10(1 - target))
    low = minimum + offset
    high = max(p.difficulty for p in problems) + offset
    if not math.isfinite(low) or not math.isfinite(high):
        raise ValueError("performance bounds exceed the numeric range")
    for _ in range(100):
        middle = low / 2 + high / 2
        if middle == low or middle == high:
            break
        expected = math.fsum(
            weights[p.problem_id] * _expected_score(middle, p.difficulty, config.scale)
            for p in problems
        ) / total
        if expected < target:
            low = middle
        else:
            high = middle
    return round(low / 2 + high / 2)


def estimate_performance(
    problems: Sequence[ContestProblem], results: Mapping[str, ProblemResult], *,
    config: PerformanceConfig = PerformanceConfig(),
) -> int:
    """Absolute integer Perf from task difficulties and binary AC outcomes only.

    w[j] = 1 + (difficulty[j] - min_difficulty)/scale
    q = (weighted_solve_fraction + smoothing/m)/(1 + 2*smoothing/m)
    Find P such that sum(w[j]*Elo(P, difficulty[j]))/sum(w) = q.

    All assigned tasks participate, including unattempted tasks. Fixed smoothing
    makes all-AC/all-unsolved outcomes finite. Timing, failed-attempt count,
    current ratings and other contestants never enter this estimate.
    """
    ordered = _problems(problems)
    return _performance(ordered, _accepted(ordered, results), config)


def _standing(accepted: Sequence[tuple[ContestProblem, ProblemResult]]) -> ContestStanding:
    penalties = []
    for _, result in accepted:
        value = _finite(result.penalty_seconds, "accepted penalty_seconds")
        if value < 0:
            raise ValueError("accepted penalty_seconds must be non-negative")
        penalties.append(value)
    total = math.fsum(penalties)
    if not math.isfinite(total):
        raise ValueError("total penalty exceeds the numeric range")
    times = [_finite(result.accepted_at_seconds, "accepted_at_seconds")
             for _, result in accepted if result.accepted_at_seconds is not None]
    if any(value < 0 for value in times):
        raise ValueError("accepted_at_seconds must be non-negative")
    return ContestStanding(len(accepted), total, max(times, default=0))


def standing_from_results(
    problems: Sequence[ContestProblem], results: Mapping[str, ProblemResult],
) -> ContestStanding:
    """ICPC-style ordering: more AC first, then smaller sum of AC penalties."""
    return _standing(_accepted(_problems(problems), results))


def performance_rating_update(
    rating: int, performance: int, *, config: RatingConfig = RatingConfig(),
) -> tuple[int, float, float]:
    """Return (integer delta, raw delta, weight), independent of the field.

    gap = abs(performance - rating)
    weight = 0.2 + 0.4 * gap / (gap + 2800) by default: 25% at a
    400-point gap, smoothly approaching 20%/60% for small/large gaps.
    Round half away from zero, symmetrically for gains and losses.
    """
    _integer(rating, "rating")
    _integer(performance, "performance")
    difference = performance - rating
    gap = abs(_finite(difference, "performance gap"))
    fraction = 1 / (1 + config.gap_scale / gap) if gap else 0
    weight = config.minimum_weight + (config.maximum_weight - config.minimum_weight) * fraction
    raw_delta = difference * weight
    delta = _round_delta(raw_delta)
    return delta, raw_delta, weight


def _round_delta(value: float) -> int:
    return math.floor(abs(value) + 0.5) * (1 if value >= 0 else -1)


def calculate_rating_changes(
    participants: Sequence[RatedPerformance], *, config: RatingConfig = RatingConfig(),
) -> dict[str, RatingChange]:
    """Smooth toward absolute Perf, then add a small, bounded rank adjustment.

    The main update depends only on the player's Rating and absolute Perf.
    For N entrants and tied-position average r, rank bonus is
    limit * (N + 1 - 2*r) / (N - 1 + prior). Defaults give +/-100 for
    the first/last of three entrants and approach +/-300 in larger fields.
    A singleton or entirely tied field gets zero bonus. Round each component
    independently so the displayed components add exactly to the final delta.
    """
    ids, keys = set(), {}
    ordered = list(participants)
    for participant in ordered:
        _identifier(participant.user_id, "user_id")
        if participant.user_id in ids:
            raise ValueError("duplicate user_id")
        ids.add(participant.user_id)
        for name in ("rating", "performance", "solved"):
            _integer(getattr(participant, name), name)
        if participant.solved < 0:
            raise ValueError("solved must be non-negative")
        penalty = _finite(participant.penalty_seconds, "penalty_seconds") if participant.solved else 0
        last = _finite(participant.last_accepted_seconds, "last_accepted_seconds") if participant.solved else 0
        if penalty < 0 or last < 0:
            raise ValueError("penalty and last AC time must be non-negative")
        keys[participant.user_id] = (-participant.solved, penalty, last)
    ordered.sort(key=lambda participant: (keys[participant.user_id], participant.user_id))
    ranks, start, n = {}, 0, len(ordered)
    while start < n:
        end = start + 1
        while end < n and keys[ordered[end].user_id] == keys[ordered[start].user_id]:
            end += 1
        for participant in ordered[start:end]:
            ranks[participant.user_id] = (start + 1, (start + 1 + end) / 2)
        start = end
    changes = {}
    for participant in ordered:
        key = keys[participant.user_id]
        rank, average_rank = ranks[participant.user_id]
        performance_delta, raw_performance_delta, weight = performance_rating_update(participant.rating, participant.performance, config=config)
        raw_rank_bonus = config.rank_bonus_limit * (n + 1 - 2 * average_rank) / (n - 1 + config.rank_bonus_prior) if n > 1 else 0
        rank_bonus = _round_delta(raw_rank_bonus)
        delta = performance_delta + rank_bonus
        changes[participant.user_id] = RatingChange(
            user_id=participant.user_id, old_rating=participant.rating,
            performance=participant.performance, solved=participant.solved,
            penalty_seconds=key[1], last_accepted_seconds=key[2],
            raw_delta=raw_performance_delta + raw_rank_bonus, delta=delta, new_rating=participant.rating + delta,
            actual_rank=rank, weight=weight,
            performance_delta=performance_delta, rank_bonus=rank_bonus,
            raw_performance_delta=raw_performance_delta, raw_rank_bonus=raw_rank_bonus,
        )
    return changes


def rate_contest(
    problems: Sequence[ContestProblem], contestants: Sequence[Contestant], *,
    performance_config: PerformanceConfig = PerformanceConfig(),
    rating_config: RatingConfig = RatingConfig(),
) -> dict[str, RatingChange]:
    """Pure Contest/Duel wrapper. Pass two contestants for a Duel.

    The caller handles eligible entrants, cancellation, initial ratings, storage
    and idempotent settlement. Zero submissions are valid all-unsolved results.
    """
    ordered = _problems(problems)
    participants = []
    for contestant in contestants:
        accepted = _accepted(ordered, contestant.results)
        standing = _standing(accepted)
        participants.append(RatedPerformance(
            contestant.user_id, contestant.rating,
            _performance(ordered, accepted, performance_config),
            standing.solved, standing.penalty_seconds, standing.last_accepted_seconds,
        ))
    return calculate_rating_changes(participants, config=rating_config)
