#ifndef QUAD_H
#define QUAD_H

#include "Vanilla.h" // We need Vanilla's basic mine count logic
#include <algorithm>
#include <vector>

namespace Quad {

inline int disjointUnsatisfiedWindowLowerBound(int size, const std::vector<std::vector<int>>& grid) {
    int best = 0;
    for (int rowOffset = 0; rowOffset <= 1; ++rowOffset) {
        for (int colOffset = 0; colOffset <= 1; ++colOffset) {
            int requiredMines = 0;
            for (int r = rowOffset; r + 1 < size; r += 2) {
                for (int c = colOffset; c + 1 < size; c += 2) {
                    bool hasMine = false;
                    bool hasUnknown = false;
                    for (int dr = 0; dr <= 1; ++dr) {
                        for (int dc = 0; dc <= 1; ++dc) {
                            hasMine = hasMine || grid[r + dr][c + dc] == -2;
                            hasUnknown = hasUnknown || grid[r + dr][c + dc] == -1;
                        }
                    }
                    if (!hasMine && hasUnknown)
                        ++requiredMines;
                }
            }
            best = std::max(best, requiredMines);
        }
    }
    return best;
}

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int currentMines, int totalMines,
                       int remainingUnrevealed) {

    // 1. Must satisfy the basic Vanilla global mine count limits
    if (!Vanilla::checkBoard(currentMines, totalMines, remainingUnrevealed)) {
        return false;
    }

    // 2. Quad specific rule: Every 2x2 area must contain AT LEAST 1 mine.
    for (int i = 0; i < size - 1; ++i) {
        for (int j = 0; j < size - 1; ++j) {
            int mines = 0;
            int unrevealed = 0;

            // Scan the 2x2 window
            for (int dx = 0; dx <= 1; ++dx) {
                for (int dy = 0; dy <= 1; ++dy) {
                    int state = grid[i + dx][j + dy];
                    if (state == -2)
                        mines++; // MINE
                    else if (state == -1)
                        unrevealed++; // UNREVEALED
                }
            }

            // Paradox: 2x2 area has no mines, and no space left to place one!
            if (mines == 0 && unrevealed == 0) {
                return false;
            }
        }
    }

    // Pairwise disjoint unsatisfied 2x2 windows each need a different future mine.
    int minesLeft = totalMines - currentMines;
    if (disjointUnsatisfiedWindowLowerBound(size, grid) > minesLeft)
        return false;

    return true;
}

} // namespace Quad

#endif // QUAD_H
