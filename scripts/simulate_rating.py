"""Reproducible, offline Contest/Duel rating stress test.

Run from the repository root:
    .venv/bin/python -m scripts.simulate_rating --output-dir data/simulations/rating
Never reads/writes real user ratings and never sends bot messages.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, replace
import json
from pathlib import Path
import random

from bot.services.rating import (
    Contestant, ContestProblem, RatingConfig, ProblemResult, RatedPerformance,
    calculate_rating_changes, rate_contest,
)

PROBLEMS = tuple(ContestProblem(chr(65 + i), 800 + 400 * i) for i in range(8))
DURATION_SECONDS = 7200


def _play(rng: random.Random, skill: int) -> dict[str, ProblemResult]:
    """Synthetic solve/skip/time outcomes, independent of the rating estimator."""
    clock = 0.0
    outcomes = {}
    for problem in PROBLEMS:
        work = (240 + 800 * 10 ** ((problem.difficulty - skill) / 1200)) * rng.uniform(.7, 1.3)
        success_probability = 1 / (1 + 10 ** ((problem.difficulty - skill) / 500))
        accepted = rng.random() < success_probability and clock + work <= DURATION_SECONDS
        if accepted:
            clock += work
            wrong_before_ac = rng.randrange(3)
            outcomes[problem.problem_id] = ProblemResult(True, round(clock) + 1200 * wrong_before_ac, round(clock))
        else:
            clock += min(work * rng.uniform(.1, .4), max(0, DURATION_SECONDS - clock))
            # Deliberately irrelevant, including "100 attempts" worth of penalty.
            outcomes[problem.problem_id] = ProblemResult(False, rng.choice([0, 100 * 1200]))
    return outcomes


def simulate(*, players: int = 20, rounds: int = 100, seed: int = 20261207):
    if players < 2 or rounds < 1:
        raise ValueError("players >= 2 and rounds >= 1 are required")
    rng = random.Random(seed)
    skills = {f"P{i + 1:02}": round(800 + 2200 * i / (players - 1)) for i in range(players)}
    contestants = [Contestant(uid, 500, _play(rng, skill)) for uid, skill in skills.items()]
    changes = rate_contest(PROBLEMS, contestants)
    assert all(abs(change.rank_bonus)<=300 for change in changes.values())
    assert all(change.delta==change.performance_delta+change.rank_bonus for change in changes.values())
    assert all(type(change.performance) is type(change.delta) is type(change.new_rating) is int for change in changes.values())
    altered = [
        replace(player, results={
            pid: result if result.accepted else ProblemResult(False, 100 * 1200)
            for pid, result in player.results.items()
        })
        for player in contestants
    ]
    assert rate_contest(PROBLEMS, altered) == changes
    scaling = []
    for n in (2, 20, 200):
        field = [RatedPerformance("leader", 1500, 1900, 5, 0)] + [
            RatedPerformance(f"other-{i:03}", 1500, 1500, 4, 0) for i in range(n - 1)
        ]
        updates = calculate_rating_changes(field)
        assert updates['leader'].performance_delta==100
        assert 0<updates['leader'].rank_bonus<=300
        assert abs(updates["leader"].delta - updates["leader"].raw_delta) < 1
        scaling.append({"participants": n, "leader_delta": updates["leader"].delta,
                        "leader_raw_delta": updates["leader"].raw_delta,
                        "leader_performance_delta": updates['leader'].performance_delta,
                        "leader_rank_bonus": updates['leader'].rank_bonus,
                        "sum_delta": sum(c.delta for c in updates.values())})
    # Maximum-surprise upset: a low-rated leader beats much higher-rated players.
    worst_field = [RatedPerformance("leader", 0, 10000, 5, 0)] + [
        RatedPerformance(f"other-{i:03}", 4000, 0, 4, 0) for i in range(players - 1)
    ]
    worst = calculate_rating_changes(worst_field)
    assert max(abs(change.delta) for change in worst.values()) < 10000
    assert all(abs(change.rank_bonus)<=300 for change in worst.values())
    boundary_problems = tuple(ContestProblem(str(i), 800 + 400 * i) for i in range(9))
    four_hard = {p.problem_id: ProblemResult(True, 0) for p in boundary_problems[-4:]}
    five_easy = {p.problem_id: ProblemResult(True, 10**12) for p in boundary_problems[:5]}
    example = rate_contest(boundary_problems, [
        Contestant("four_hard", 1500, four_hard), Contestant("five_easy", 1500, five_easy),
    ])
    assert example["four_hard"].performance > example["five_easy"].performance
    assert example["four_hard"].performance_delta > example["five_easy"].performance_delta
    assert example["four_hard"].rank_bonus < 0 < example["five_easy"].rank_bonus
    ratings = {uid: 500 for uid in skills}
    season_max_delta = 0
    for _ in range(rounds):
        field = [Contestant(uid, ratings[uid], _play(rng, skill)) for uid, skill in skills.items()]
        updates = rate_contest(PROBLEMS, field)
        assert all(abs(update.rank_bonus)<=300 for update in updates.values())
        assert max(abs(update.delta) for update in updates.values()) < 10000
        ratings = {uid: update.new_rating for uid, update in updates.items()}
        season_max_delta = max(season_max_delta, *(abs(update.delta) for update in updates.values()))
    report = {
        "seed": seed, "players": players, "problems": len(PROBLEMS),
        "duration_seconds": DURATION_SECONDS,
        "minimum_weight": RatingConfig().minimum_weight, "maximum_weight": RatingConfig().maximum_weight,
        "gap_scale": RatingConfig().gap_scale,
        "normalization": "Absolute Perf smoothing + bounded ACM rank bonus",
        "single_contest": {
            "sum_delta": sum(c.delta for c in changes.values()),
            "max_gain": max(c.delta for c in changes.values()),
            "max_loss": min(c.delta for c in changes.values()),
            "total_rating_before": 500 * players,
            "total_rating_after": sum(c.new_rating for c in changes.values()),
            "failed_penalty_invariance": True,
        },
        "rank_and_perf": {
            "four_hard": asdict(example["four_hard"]),
            "five_easy": asdict(example["five_easy"]),
        },
        "population_scaling": scaling,
        "maximum_surprise_max_abs_delta": max(abs(c.delta) for c in worst.values()),
        "repeated_contests": {
            "rounds": rounds, "max_abs_delta": season_max_delta,
            "total_rating_before": 500 * players, "total_rating_after": sum(ratings.values()),
            "final_min_rating": min(ratings.values()), "final_max_rating": max(ratings.values()),
        },
    }
    return contestants, changes, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--players", type=int, default=20)
    parser.add_argument("--rounds", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20261207)
    parser.add_argument("--output-dir", type=Path, default=Path("data/simulations/rating"))
    args = parser.parse_args()
    contestants, changes, report = simulate(players=args.players, rounds=args.rounds, seed=args.seed)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "inputs.json").write_text(json.dumps({
        "problems": [asdict(problem) for problem in PROBLEMS],
        "duration_seconds": DURATION_SECONDS, "contestants": [asdict(player) for player in contestants],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    players = {player.user_id: player for player in contestants}
    with (args.output_dir / "contest.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["user_id", "solved", "accepted_penalty_seconds", "performance", "old_rating", "delta", "new_rating"])
        for change in sorted(changes.values(), key=lambda c: (-c.solved, c.penalty_seconds, c.user_id)):
            results = players[change.user_id].results.values()
            writer.writerow([
                change.user_id, sum(result.accepted for result in results),
                sum(result.penalty_seconds for result in results if result.accepted),
                change.performance, change.old_rating, change.delta, change.new_rating,
            ])
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("Artifacts:", args.output_dir.resolve())


if __name__ == "__main__":
    main()
