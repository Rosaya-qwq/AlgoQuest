from dataclasses import replace
from itertools import permutations
import math
import random

import pytest

from bot.services import rating
from bot.services.rating import (
    Contestant, ContestProblem, EloConfig, PerformanceConfig, ProblemResult,
    RatedPerformance, calculate_rating_changes, estimate_performance,
    rate_contest, standing_from_results,
)

PROBLEMS = [
    ContestProblem("A", 1000), ContestProblem("B", 1400),
    ContestProblem("C", 1800), ContestProblem("D", 2200),
]


def perf(results, *, problems=PROBLEMS):
    return estimate_performance(problems, results)


def player(uid="a", current=1500, performance=1500, solved=1, penalty=1000):
    return RatedPerformance(uid, current, performance, solved, penalty)


def test_single_problem_performance_matches_analytical_solution():
    problems = [ContestProblem("A", 1500)]
    assert perf({"A": ProblemResult(True)}, problems=problems) == round(1500 + 400 * math.log10(3))
    assert perf({}, problems=problems) == round(1500 - 400 * math.log10(3))


def test_harder_solved_problem_gives_higher_absolute_performance():
    assert perf({"D": ProblemResult(True)}) > perf({"A": ProblemResult(True)})


def test_difficulty_shift_translates_absolute_performance():
    results = {"A": ProblemResult(True), "C": ProblemResult(True)}
    shifted = [replace(p, difficulty=p.difficulty + 400) for p in PROBLEMS]
    assert perf(results, problems=shifted) == perf(results) + 400


@pytest.mark.parametrize("ignored", [None, 0, 100, 10**12, -1, float("nan"), float("inf")])
def test_unsolved_penalty_or_failed_attempts_do_not_affect_either_component(ignored):
    results = {"A": ProblemResult(False, ignored)}
    assert perf(results) == perf({})
    assert standing_from_results(PROBLEMS, results) == standing_from_results(PROBLEMS, {})
    # The API deliberately has no failed-attempt-count input.


def test_absolute_performance_and_standings_are_independent():
    first = {"A": ProblemResult(True, 10), "D": ProblemResult(False, 10**6)}
    second = {"A": ProblemResult(True, 10000), "D": ProblemResult(False, 0)}
    assert perf(first) == perf(second)
    assert standing_from_results(PROBLEMS, first).penalty_seconds == 10
    assert standing_from_results(PROBLEMS, second).penalty_seconds == 10000


def test_all_ac_all_unsolved_finite_and_every_ac_helps():
    values = [perf({p.problem_id: ProblemResult(True) for p in PROBLEMS[:count]})
              for count in range(len(PROBLEMS) + 1)]
    assert all(type(value) is int for value in values)
    assert values == sorted(set(values))


def test_performance_input_order_and_current_rating_do_not_matter():
    results = {"A": ProblemResult(True, 10), "C": ProblemResult(True, 30)}
    assert perf(results) == perf(dict(reversed(list(results.items()))), problems=list(reversed(PROBLEMS)))
    first = rate_contest(PROBLEMS, [Contestant("a", 800, results)])["a"]
    second = rate_contest(PROBLEMS, [Contestant("a", 2800, results)])["a"]
    assert first.performance == second.performance == perf(results)
    assert first.delta == second.delta == 0


@pytest.mark.parametrize("penalty", [None, -1, float("nan"), float("inf"), True])
def test_standing_requires_valid_ac_penalty_but_perf_does_not_read_it(penalty):
    results = {"A": ProblemResult(True, penalty)}
    assert perf(results) == perf({"A": ProblemResult(True)})
    with pytest.raises(ValueError, match="penalty"):
        standing_from_results(PROBLEMS, results)
    with pytest.raises(ValueError, match="penalty"):
        rate_contest(PROBLEMS, [Contestant("a", 1500, results)])


@pytest.mark.parametrize("problems", [
    [], [ContestProblem("A", 1000), ContestProblem("A", 2000)],
    [ContestProblem("", 1000)], [ContestProblem("A", float("nan"))],
    [ContestProblem("A", 1000.5)], [ContestProblem("A", True)],
])
def test_invalid_problem_set_rejected(problems):
    with pytest.raises(ValueError):
        perf({}, problems=problems)


def test_missing_assigned_task_is_unsolved_unassigned_task_invalid():
    assert perf({}) == perf({p.problem_id: ProblemResult(False, 1000) for p in PROBLEMS})
    with pytest.raises(ValueError, match="unassigned"):
        perf({"other": ProblemResult(True)})


def test_duel_transfer_matches_hand_calculation():
    changes = calculate_rating_changes([player("a", performance=1900, solved=2), player("b")])
    gain = 64 * .5 * (.25 + .75 * 10 / 11)
    assert changes["a"].raw_delta == pytest.approx(gain)
    assert changes["a"].delta == 30 and changes["b"].delta == -30
    assert changes["a"].new_rating == 1530 and changes["b"].new_rating == 1470


def test_more_solves_win_even_when_perf_lower_and_penalty_enormous():
    changes = calculate_rating_changes([
        player("a", performance=1000, solved=5, penalty=10**12),
        player("b", performance=2500, solved=4, penalty=0),
    ])
    assert changes["a"].delta > 0 > changes["b"].delta


def test_equal_solve_count_uses_ac_penalty_not_perf_to_decide_winner():
    changes = calculate_rating_changes([
        player("a", performance=1000, penalty=100),
        player("b", performance=2500, penalty=101),
    ])
    assert changes["a"].delta > 0 > changes["b"].delta


def test_identical_standings_do_not_exchange_points_even_with_different_ratings_or_perf():
    changes = calculate_rating_changes([
        player("a", current=3000, performance=2500),
        player("b", current=1000, performance=500),
    ])
    assert all(change.delta == change.raw_delta == 0 for change in changes.values())


def test_all_unsolved_ignore_penalties_and_dont_exchange_points():
    changes = calculate_rating_changes([
        player("a", current=3000, performance=2500, solved=0, penalty=100 * 1200),
        player("b", current=1000, performance=500, solved=0, penalty=0),
    ])
    assert all(change.delta == 0 and change.penalty_seconds == 0 for change in changes.values())


def test_perf_disagreement_reduces_magnitude_never_flips_direction():
    gains = []
    for performance in (-2000, 1000, 1499, 1500, 1501, 2000, 5000):
        changes = calculate_rating_changes([
            player("a", performance=performance, solved=2), player("b"),
        ])
        gains.append(changes["a"].raw_delta)
        assert changes["a"].raw_delta > 0 > changes["b"].raw_delta
        assert changes["a"].delta >= 0 >= changes["b"].delta
    assert gains == sorted(gains)
    assert min(gains) >= 8 and max(gains) <= 32


def test_perf_multiplier_is_continuous_across_equal_perf():
    config = EloConfig()
    left = rating._performance_weight(1500 - 1e-6, 1500, config)
    middle = rating._performance_weight(1500, 1500, config)
    right = rating._performance_weight(1500 + 1e-6, 1500, config)
    assert left < middle < right
    assert right - left < 1e-7
    deltas = [calculate_rating_changes([player("a", performance=p, solved=2), player("b")])["a"].raw_delta
              for p in range(1495, 1506)]
    assert all(0 < b - a < .1 for a, b in zip(deltas, deltas[1:]))


def test_lower_rated_winner_gets_larger_transfer():
    gains = [calculate_rating_changes([player("a", current=r, solved=2), player("b")])["a"].raw_delta
             for r in (1000, 1500, 2000)]
    assert gains[0] > gains[1] > gains[2] > 0


def test_input_order_cannot_affect_pair_updates_or_integer_rounding():
    field = [player("a", current=1200, performance=1900, solved=3),
             player("b", current=1800, performance=1600, solved=2),
             player("c", current=1700, performance=1400, solved=2, penalty=2000),
             player("d", current=1500, performance=1200, solved=1)]
    baseline = calculate_rating_changes(field)
    for ordering in permutations(field):
        assert calculate_rating_changes(ordering) == baseline


def test_empty_singleton_extreme_rating_differences_and_no_rating_floor():
    assert calculate_rating_changes([]) == {}
    assert calculate_rating_changes([player(current=-20)])["a"].new_rating == -20
    changes = calculate_rating_changes([
        player("a", current=-100000, performance=100000, solved=2),
        player("b", current=100000, performance=-100000),
    ])
    assert changes["a"].delta == 64 and changes["b"].delta == -64
    changes = calculate_rating_changes([player("a", current=0, solved=2), player("b", current=0)])
    assert changes["b"].new_rating < 0
    assert sum(c.new_rating for c in changes.values()) == 0


@pytest.mark.parametrize("n", [2, 20, 200])
def test_opponent_count_normalization_prevents_stacking(n):
    field = [player("leader", performance=1900, solved=5)] + [
        player(f"other-{i:03}", solved=4) for i in range(n - 1)
    ]
    changes = calculate_rating_changes(field)
    expected = 64 * .5 * (.25 + .75 * 10 / 11)
    assert changes["leader"].raw_delta == pytest.approx(expected)
    assert abs(changes["leader"].delta - expected) < 1
    assert sum(c.delta for c in changes.values()) == 0


def test_random_fields_preserve_integer_zero_sum_bounds_and_top_bottom_direction():
    rng = random.Random(20261207)
    for n in range(2, 41):
        field = [player(str(i), rng.randrange(-500, 3500), rng.randrange(-1000, 4000),
                        rng.randrange(9), rng.randrange(20000)) for i in range(n)]
        changes = calculate_rating_changes(field)
        assert sum(c.delta for c in changes.values()) == 0
        assert sum(c.new_rating for c in changes.values()) == sum(p.rating for p in field)
        assert math.fsum(c.raw_delta for c in changes.values()) == pytest.approx(0, abs=1e-10)
        ranking = sorted(field, key=lambda p: (-p.solved, p.penalty_seconds if p.solved else 0))
        assert changes[ranking[0].user_id].delta >= 0
        assert changes[ranking[-1].user_id].delta <= 0
        for c in changes.values():
            assert type(c.old_rating) is type(c.new_rating) is type(c.delta) is type(c.performance) is int
            assert abs(c.delta) <= 64
            assert abs(c.delta - c.raw_delta) <= 1 + 1e-10


@pytest.mark.parametrize("field", [
    [player("x"), player("x")], [player("")],
    [player(current=True)], [player(current=1500.5)], [player(performance=1500.5)],
    [player(solved=-1)], [player(solved=True)], [player(penalty=-1)], [player(penalty=float("nan"))],
])
def test_invalid_rated_participants_rejected(field):
    with pytest.raises(ValueError):
        calculate_rating_changes(field)


@pytest.mark.parametrize("kwargs", [{"scale": 0}, {"smoothing": 0}, {"scale": float("inf")}])
def test_invalid_performance_config_rejected(kwargs):
    with pytest.raises(ValueError):
        PerformanceConfig(**kwargs)


@pytest.mark.parametrize("kwargs", [
    {"scale": 0}, {"k_factor": 0}, {"k_factor": float("nan")},
    {"minimum_performance_weight": -1}, {"minimum_performance_weight": 1.1},
])
def test_invalid_elo_config_rejected(kwargs):
    with pytest.raises(ValueError):
        EloConfig(**kwargs)


def test_wrapper_uses_independent_perf_and_rank_without_mutation():
    problems = [ContestProblem(str(i), 800 + 400 * i) for i in range(9)]
    hard_four = {p.problem_id: ProblemResult(True, 0) for p in problems[-4:]}
    easy_five = {p.problem_id: ProblemResult(True, 10**12) for p in problems[:5]}
    contestants = [Contestant("four", 1500, hard_four), Contestant("five", 1500, easy_five)]
    changes = rate_contest(problems, contestants)
    assert changes["four"].performance > changes["five"].performance
    assert changes["four"].solved < changes["five"].solved
    assert changes["four"].delta < 0 < changes["five"].delta
    expected = []
    for c in contestants:
        standing = standing_from_results(problems, c.results)
        expected.append(RatedPerformance(c.user_id, c.rating, perf(c.results, problems=problems),
                                         standing.solved, standing.penalty_seconds))
    assert changes == calculate_rating_changes(expected)
    assert all(result.penalty_seconds == 0 for result in hard_four.values())


def test_twenty_player_simulation_has_no_inflation_or_population_stacking():
    from scripts.simulate_rating import simulate

    contestants, changes, report = simulate(players=20, rounds=5, seed=20261207)
    assert len(contestants) == len(changes) == 20
    assert report["single_contest"]["sum_delta"] == 0
    assert report["single_contest"]["failed_penalty_invariance"]
    assert report["repeated_contests"]["total_rating_before"] == report["repeated_contests"]["total_rating_after"] == 30000
    raw = [item["leader_raw_delta"] for item in report["population_scaling"]]
    assert raw == pytest.approx([raw[0]] * 3)
    assert report["rank_over_perf"]["four_hard"]["performance"] > report["rank_over_perf"]["five_easy"]["performance"]
    assert report["rank_over_perf"]["four_hard"]["delta"] < 0 < report["rank_over_perf"]["five_easy"]["delta"]
