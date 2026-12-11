from dataclasses import replace
from itertools import permutations
import math
import random

import pytest

from bot.services import rating
from bot.services.rating import (
    Contestant, ContestProblem, RatingConfig, PerformanceConfig, ProblemResult,
    RatedPerformance, calculate_rating_changes, estimate_performance,
    rate_contest, standing_from_results, performance_rating_update,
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
    assert first.performance_delta > second.performance_delta
    assert first.rank_bonus == second.rank_bonus == 0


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



def test_screenshot_three_player_correction_from_original_500():
    changes=calculate_rating_changes([
        player('2734873802',500,3122,3,100),
        player('3479683898',500,2441,2,200),
        player('1519912232',500,1930,1,300),
    ])
    assert [(c.performance_delta,c.rank_bonus,c.delta,c.new_rating) for c in changes.values()]==[
        (1032,100,1132,1632),(706,0,706,1206),(479,-100,379,879)]


def test_performance_weight_is_smooth_symmetric_and_in_20_to_60_percent():
    weights=[]
    for gap in [0,1,100,399,400,401,1000,2800,10000,10**9]:
        delta,raw,weight=performance_rating_update(500,500+gap)
        loss,negative,other_weight=performance_rating_update(500,500-gap)
        assert 0.2<=weight<=0.6
        assert delta==-loss and raw==-negative and weight==other_weight
        assert abs(delta-raw)<=0.5
        weights.append(weight)
    assert weights==sorted(weights)
    assert performance_rating_update(500,900)==(100,100.0,0.25)
    assert weights[5]-weights[3]<0.001


def test_performance_component_ignores_ranks_penalties_opponents_and_field_size():
    target=player('target',500,2441,1,10000)
    baseline=calculate_rating_changes([target])['target']
    for n in (2,20,200):
        field=[replace(target,solved=5,penalty_seconds=0)]+[
            player(str(i),current=100*i,performance=4000-i,solved=i%6) for i in range(n-1)]
        result=calculate_rating_changes(field)['target']
        assert (result.performance_delta,result.weight)==(baseline.performance_delta,baseline.weight)


def test_more_solves_and_lower_penalty_change_bonus_only():
    baseline=calculate_rating_changes([player('a',performance=2500,solved=1),player('b',performance=1000,solved=2)])
    altered=calculate_rating_changes([player('a',performance=2500,solved=3),player('b',performance=1000,solved=2)])
    assert baseline['a'].performance_delta==altered['a'].performance_delta
    assert baseline['a'].rank_bonus==-60 and altered['a'].rank_bonus==60
    assert baseline['a'].delta>baseline['b'].delta  # Perf remains the main component here.
    tie=calculate_rating_changes([player('a',penalty=100),player('b',penalty=101)])
    assert tie['a'].rank_bonus==60 and tie['b'].rank_bonus==-60
    assert tie['a'].performance_delta==tie['b'].performance_delta==0


def test_tied_entrants_share_average_rank_bonus_and_acm_display_rank():
    changes=calculate_rating_changes([player('a',solved=3),player('b',solved=3),player('c',solved=2)])
    assert [c.actual_rank for c in changes.values()]==[1,1,3]
    assert [c.rank_bonus for c in changes.values()]==[50,50,-100]
    tied=calculate_rating_changes([player('a',current=3000),player('b',current=1000)])
    assert all(c.rank_bonus==0 and c.actual_rank==1 for c in tied.values())


def test_singleton_updates_from_perf_and_empty_field_has_no_change():
    assert calculate_rating_changes([])=={}
    change=calculate_rating_changes([player(current=500,performance=3122)])['a']
    assert change.new_rating==1532 and change.rank_bonus==0
    assert calculate_rating_changes([player(current=1500,performance=1500)])['a'].delta==0


def test_same_solves_and_penalty_use_last_ac_time_only_for_bonus():
    field=[replace(player('early'),last_accepted_seconds=10),replace(player('late'),last_accepted_seconds=11)]
    changes=calculate_rating_changes(field)
    assert changes['early'].actual_rank==1 and changes['late'].actual_rank==2
    assert changes['early'].performance_delta==changes['late'].performance_delta==0
    assert changes['early'].rank_bonus==60 and changes['late'].rank_bonus==-60


def test_all_unsolved_ignore_penalties_and_last_ac_time():
    field=[player('a',solved=0,penalty=120000),player('b',solved=0)]
    changed=[replace(p,penalty_seconds=float('nan'),last_accepted_seconds=float('nan')) for p in field]
    assert calculate_rating_changes(field)==calculate_rating_changes(changed)
    assert all(c.rank_bonus==0 and c.penalty_seconds==0 for c in calculate_rating_changes(field).values())


def test_input_order_does_not_change_results_or_tie_rounding():
    field=[player('a',1200,1900,3),player('b',1800,1600,2),player('c',1700,1400,2),player('d',1500,1200,1)]
    baseline=calculate_rating_changes(field)
    for ordering in permutations(field):
        assert calculate_rating_changes(ordering)==baseline


def test_gains_increase_smoothly_with_the_performance_gap():
    values=[performance_rating_update(500,p)[1] for p in range(-2000,5001)]
    assert values==sorted(values)
    assert max(b-a for a,b in zip(values,values[1:]))<0.6


def test_half_point_rounding_is_symmetric():
    config=RatingConfig(minimum_weight=0.5,maximum_weight=0.5)
    assert performance_rating_update(500,501,config=config)[0]==1
    assert performance_rating_update(500,499,config=config)[0]==-1


def test_repeated_identical_singleton_perf_converges_without_overshooting():
    for initial,performance in [(500,3122),(3000,1000),(-1000,1500)]:
        value=initial
        for _ in range(100):
            update=calculate_rating_changes([player(current=value,performance=performance)])['a']
            assert min(value,performance)<=update.new_rating<=max(value,performance)
            value=update.new_rating
        assert abs(value-performance)<=2


@pytest.mark.parametrize('n',[2,20,200,2000])
def test_rank_bonus_never_exceeds_300_or_stacks_by_opponent(n):
    field=[player(str(i),performance=1500,solved=n-i) for i in range(n)]
    changes=calculate_rating_changes(field)
    assert 0<changes['0'].rank_bonus<=300
    assert -300<=changes[str(n-1)].rank_bonus<0
    assert sum(c.rank_bonus for c in changes.values())==0
    assert all(c.performance_delta==0 for c in changes.values())


def test_random_fields_have_consistent_integer_components_without_zero_sum_requirement():
    rng=random.Random(20261211)
    for n in range(1,30):
        field=[player(str(i),rng.randrange(-500,3500),rng.randrange(-1000,4000),rng.randrange(9),rng.randrange(20000)) for i in range(n)]
        for c in calculate_rating_changes(field).values():
            assert type(c.new_rating) is type(c.delta) is type(c.performance) is int
            assert c.delta==c.performance_delta+c.rank_bonus
            assert c.new_rating==c.old_rating+c.delta
            assert abs(c.delta-c.raw_delta)<=1.000001
            assert -300<=c.rank_bonus<=300
            assert min(c.old_rating,c.performance)<=c.old_rating+c.performance_delta<=max(c.old_rating,c.performance)
    positive=calculate_rating_changes([player('a',500,2500,2),player('b',500,2000,1)])
    assert sum(c.delta for c in positive.values())>0


@pytest.mark.parametrize('field',[
    [player('x'),player('x')],[player('')],[player(current=True)],
    [player(current=1500.5)],[player(performance=1500.5)],
    [player(solved=-1)],[player(solved=True)],[player(penalty=-1)],[player(penalty=float('nan'))],
])
def test_invalid_rated_participants_rejected(field):
    with pytest.raises(ValueError):
        calculate_rating_changes(field)


@pytest.mark.parametrize('kwargs',[{'scale':0},{'smoothing':0},{'scale':float('inf')}])
def test_invalid_performance_config_rejected(kwargs):
    with pytest.raises(ValueError):
        PerformanceConfig(**kwargs)


@pytest.mark.parametrize('kwargs',[
    {'minimum_weight':0.19},{'maximum_weight':0.61},{'minimum_weight':0.5,'maximum_weight':0.4},
    {'gap_scale':0},{'gap_scale':float('nan')},{'rank_bonus_limit':301},
    {'rank_bonus_limit':-1},{'rank_bonus_limit':1.5},{'rank_bonus_prior':0},
])
def test_invalid_rating_config_rejected(kwargs):
    with pytest.raises(ValueError):
        RatingConfig(**kwargs)


def test_wrapper_keeps_acm_rank_separate_from_performance_without_mutation():
    problems=[ContestProblem(str(i),800+400*i) for i in range(9)]
    hard_four={p.problem_id:ProblemResult(True,0) for p in problems[-4:]}
    easy_five={p.problem_id:ProblemResult(True,10**12) for p in problems[:5]}
    contestants=[Contestant('four',1500,hard_four),Contestant('five',1500,easy_five)]
    changes=rate_contest(problems,contestants)
    assert changes['four'].performance>changes['five'].performance
    assert changes['four'].performance_delta>changes['five'].performance_delta
    assert changes['four'].actual_rank==2 and changes['five'].actual_rank==1
    assert changes['four'].rank_bonus==-60 and changes['five'].rank_bonus==60
    expected=[]
    for c in contestants:
        standing=standing_from_results(problems,c.results)
        expected.append(RatedPerformance(c.user_id,c.rating,perf(c.results,problems=problems),standing.solved,standing.penalty_seconds))
    assert changes==calculate_rating_changes(expected)
    assert all(result.penalty_seconds==0 for result in hard_four.values())


def test_twenty_player_simulation_has_independent_performance_and_bounded_bonus():
    from scripts.simulate_rating import simulate
    contestants,changes,report=simulate(players=20,rounds=5,seed=20261207)
    assert len(contestants)==len(changes)==20
    assert report['single_contest']['failed_penalty_invariance']
    assert report['repeated_contests']['total_rating_before']==10000
    assert {row['leader_performance_delta'] for row in report['population_scaling']}=={100}
    assert all(0<row['leader_rank_bonus']<=300 for row in report['population_scaling'])
    assert report['rank_and_perf']['four_hard']['performance']>report['rank_and_perf']['five_easy']['performance']
    assert report['rank_and_perf']['four_hard']['rank_bonus']<0<report['rank_and_perf']['five_easy']['rank_bonus']
