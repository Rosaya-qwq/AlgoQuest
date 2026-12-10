"""Pure absolute Performance and rank-directed zero-sum Elo for Contest/Duel.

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
class EloConfig:
    k_factor: float = 64.0
    scale: float = 400.0
    minimum_performance_weight: float = 0.25

    def __post_init__(self) -> None:
        if _finite(self.k_factor, "k_factor") <= 0:
            raise ValueError("k_factor must be positive")
        if _finite(self.scale, "scale") <= 0:
            raise ValueError("scale must be positive")
        if not 0 <= _finite(self.minimum_performance_weight, "minimum_performance_weight") <= 1:
            raise ValueError("minimum_performance_weight must be between 0 and 1")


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


@dataclass(frozen=True)
class ContestStanding:
    solved: int
    penalty_seconds: float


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
    return ContestStanding(len(accepted), total)


def standing_from_results(
    problems: Sequence[ContestProblem], results: Mapping[str, ProblemResult],
) -> ContestStanding:
    """ICPC-style ordering: more AC first, then smaller sum of AC penalties."""
    return _standing(_accepted(_problems(problems), results))


def _round_zero_sum(raw: Mapping[str, float]) -> dict[str, int]:
    """Largest remainders; stable user-ID tie break; integer sum is exactly zero."""
    rounded = {uid: math.floor(delta) for uid, delta in raw.items()}
    remainder = -sum(rounded.values())
    if not 0 <= remainder <= len(rounded):
        raise ArithmeticError("raw rating deltas do not sum to zero")
    order = sorted(raw, key=lambda uid: (-(raw[uid] - rounded[uid]), uid))
    for uid in order[:remainder]:
        rounded[uid] += 1
    return rounded


class _Sum:
    """Constant-memory Neumaier compensated sum."""

    def __init__(self) -> None:
        self.total = 0.0
        self.error = 0.0

    def add(self, value: float) -> None:
        updated = self.total + value
        self.error += ((self.total - updated) + value) if abs(self.total) >= abs(value) else ((value - updated) + self.total)
        self.total = updated

    def value(self) -> float:
        return self.total + self.error


def _performance_weight(winner: float, loser: float, config: EloConfig) -> float:
    floor = config.minimum_performance_weight
    return floor + (1 - floor) * _expected_score(winner, loser, config.scale)


def calculate_rating_changes(
    participants: Sequence[RatedPerformance], *, config: EloConfig = EloConfig(),
) -> dict[str, RatingChange]:
    """Rank sets each pair's direction; continuous Perf weight sets magnitude.

    For a ranked winner w and loser l:
        weight = floor + (1-floor)*Elo(perf_w, perf_l)
        gain = K/(N-1) * Elo(rating_l, rating_w) * weight
    Winner gains exactly what loser loses. Equal standings exchange nothing.
    This is smooth in rating/performance for fixed standings before integer
    rounding. No per-user K, floor on new ratings or per-user normalization.
    """
    ordered = list(participants)
    ids: set[str] = set()
    standings: dict[str, ContestStanding] = {}
    for p in ordered:
        _identifier(p.user_id, "user_id")
        if p.user_id in ids:
            raise ValueError("duplicate user_id")
        ids.add(p.user_id)
        _integer(p.rating, "rating")
        _integer(p.performance, "performance")
        _integer(p.solved, "solved")
        if p.solved < 0:
            raise ValueError("solved must be non-negative")
        # No AC means no AC penalty, irrespective of irrelevant failed-task data.
        penalty = _finite(p.penalty_seconds, "penalty_seconds") if p.solved else 0.0
        if penalty < 0:
            raise ValueError("penalty_seconds must be non-negative")
        standings[p.user_id] = ContestStanding(p.solved, penalty)
    ordered.sort(key=lambda p: p.user_id)
    transfers = {p.user_id: _Sum() for p in ordered}
    if len(ordered) > 1:
        factor = config.k_factor / (len(ordered) - 1)
        for i, first in enumerate(ordered):
            for second in ordered[i + 1:]:
                left, right = standings[first.user_id], standings[second.user_id]
                left_key = (-left.solved, left.penalty_seconds)
                right_key = (-right.solved, right.penalty_seconds)
                if left_key == right_key:
                    continue
                winner, loser = (first, second) if left_key < right_key else (second, first)
                # Compute the upset probability directly, avoiding 1-E cancellation.
                gain = factor * _expected_score(loser.rating, winner.rating, config.scale)
                gain *= _performance_weight(winner.performance, loser.performance, config)
                transfers[winner.user_id].add(gain)
                transfers[loser.user_id].add(-gain)
    raw = {uid: value.value() for uid, value in transfers.items()}
    integer = _round_zero_sum(raw)
    return {
        p.user_id: RatingChange(
            user_id=p.user_id, old_rating=p.rating, performance=p.performance,
            solved=p.solved, penalty_seconds=standings[p.user_id].penalty_seconds,
            raw_delta=raw[p.user_id], delta=integer[p.user_id],
            new_rating=p.rating + integer[p.user_id],
        )
        for p in ordered
    }


def rate_contest(
    problems: Sequence[ContestProblem], contestants: Sequence[Contestant], *,
    performance_config: PerformanceConfig = PerformanceConfig(),
    elo_config: EloConfig = EloConfig(),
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
            standing.solved, standing.penalty_seconds,
        ))
    return calculate_rating_changes(participants, config=elo_config)
