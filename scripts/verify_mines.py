"""Check installed mines assets locally, without starting NoneBot or touching player data."""

from contextlib import closing
import sqlite3

from bot.services.mines import ASSETS, Puzzle, _opening, judge
from bot.services.mines_render import draw_board


def verify():
    sizes = examples = completed = automatic = 0
    with closing(sqlite3.connect((ASSETS / "bank.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        records = db.execute(
            """SELECT rule,size,pid,mines,tokens,colored FROM puzzles
          WHERE (rule,size,pid) IN (SELECT rule,size,min(pid) FROM puzzles GROUP BY rule,size)
          ORDER BY rule,size"""
        )
        for row in records:
            p, result = _opening(Puzzle(*row))
            assert result == judge(p, result.progress, "open")
            assert not result.board.complete
            automatic += p.initial.count(".") - result.progress.count(".")
            with draw_board(result.board) as image:
                assert image.width > 0 and image.height > 0
            sizes += 1
            if p.size == 5:
                # Refute one incorrect mine claim and one incorrect safe claim
                # using only squares still unknown in the published opening.
                for mine in (True, False):
                    i = next(
                        i for i, t in enumerate(p.tokens)
                        if result.progress[i] == "." and (t == "f") == mine
                    )
                    action = "safe" if mine else "mine"
                    refuted = judge(p, result.progress, action, (i,))
                    assert refuted.status == "counterexample" and refuted.target == i
                    assert refuted.progress == result.progress and refuted.board == result.board
                    with draw_board(result.board, refuted.witness, i):
                        pass
                    examples += 1
                state = result.progress
                while not result.board.complete:
                    hint = judge(p, state, "hint")
                    assert hint.status in {"safe", "mine"} and state[hint.target] == "."
                    claimed = "f" if hint.status == "mine" else "o"
                    result = judge(p, state, "batch", claims={hint.target: claimed})
                    assert result.status == "accepted" and result.progress[hint.target] == claimed
                    automatic += state.count(".") - result.progress.count(".") - 1
                    state = result.progress
                assert "." not in state and state.count("f") == p.mines
                completed += 1
            print(f"[mines] {p.rule} {p.size}x{p.size} {p.pid} ok", flush=True)
    print(f"boards={sizes} counterexamples={examples} solved={completed} automatic={automatic}")
    assert (sizes, examples, completed) == (716, 358, 179)


if __name__ == "__main__":
    verify()
