#pragma once
#include "Position.h"

namespace MineVar {
// A safe claim is refuted by a mine, and a mine claim by a safe cell.
// The search has no access to the record, unopened clues or model scores.
// Precondition: the server has already validated a solution to the position.
inline std::optional<std::string> counterexample(const MinesweeperBoard& visible, int at, bool claimMine) {
    const int n = visible.getSize();
    if (at < 0 || at >= n*n || visible.getCell(at/n,at%n) != UNREVEALED)
        throw std::invalid_argument("target is outside the board or already known");
    auto opposite = visible;
    opposite.setCell(at/n,at%n,claimMine ? SAFE_UNKNOWN : MINE);
    auto result = ContradictionSolver(opposite).findSolution();
    if (!result) return std::nullopt;

    // Re-check the complete layout with the original clue texts and field rules.
    std::string layout;
    for (int i = 0; i < n*n; ++i) {
        int r = i/n, c = i%n, state = result->at(r).at(c);
        if (state == UNREVEALED) throw std::logic_error("incomplete witness");
        if (opposite.getCell(r,c) == UNREVEALED) opposite.setCell(r,c,state);
        else if (opposite.getCell(r,c) != state) throw std::logic_error("witness changed a fixed cell");
        layout += state == MINE ? '*' : '.';
    }
    if (!ContradictionSolver(opposite).hasSolution()) throw std::logic_error("invalid witness");
    return layout;
}
} // namespace MineVar
