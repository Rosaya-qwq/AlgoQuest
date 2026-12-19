#ifndef CONNECTED_H
#define CONNECTED_H

#include "Vanilla.h"
#include <deque>
#include <limits>
#include <vector>

namespace Connected {

inline void dfsReach(int r, int c, int size, const std::vector<std::vector<int>>& grid,
                     std::vector<std::vector<bool>>& visited) {
    visited[r][c] = true;
    for (int dr = -1; dr <= 1; ++dr) {
        for (int dc = -1; dc <= 1; ++dc) {
            if (dr == 0 && dc == 0)
                continue;
            int nr = r + dr;
            int nc = c + dc;
            if (nr >= 0 && nr < size && nc >= 0 && nc < size) {
                // We can traverse through either MINE (-2) or UNREVEALED (-1)
                if (!visited[nr][nc] && (grid[nr][nc] == -2 || grid[nr][nc] == -1)) {
                    dfsReach(nr, nc, size, grid, visited);
                }
            }
        }
    }
}

// Validates if the board state is still valid for Connected mode
inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int currentMines, int totalMines,
                       int remainingUnrevealed) {

    // 1. Must satisfy the basic Vanilla global mine count limits
    if (!Vanilla::checkBoard(currentMines, totalMines, remainingUnrevealed)) {
        return false;
    }

    // 2. Connected specific rule: All mines must be 8-way connected.
    // If there are 0 or 1 mines currently placed, it's trivially possible to connect them.
    if (currentMines <= 1)
        return true;

    std::vector<std::vector<bool>> visited(size, std::vector<bool>(size, false));
    bool foundFirstMine = false;
    int firstMineR = -1;
    int firstMineC = -1;

    // Find the first mine and explore all reachable potential mines
    for (int i = 0; i < size; ++i) {
        for (int j = 0; j < size; ++j) {
            if (grid[i][j] == -2) { // Found a MINE
                if (!foundFirstMine) {
                    firstMineR = i;
                    firstMineC = j;
                    dfsReach(i, j, size, grid, visited);
                    foundFirstMine = true;
                } else {
                    // If we find another MINE that was NOT reached by our DFS,
                    // it means it's isolated by safe cells! Contradiction found!
                    if (!visited[i][j]) {
                        return false;
                    }
                }
            }
        }
    }

    // A path to every confirmed mine must fit in the remaining mine budget.
    // Entering an unknown cell costs one future mine; confirmed mines cost zero.
    const int infinity = std::numeric_limits<int>::max() / 4;
    std::vector<std::vector<int>> distance(size, std::vector<int>(size, infinity));
    std::deque<std::pair<int, int>> pending;
    distance[firstMineR][firstMineC] = 0;
    pending.push_front({firstMineR, firstMineC});
    while (!pending.empty()) {
        auto [r, c] = pending.front();
        pending.pop_front();
        for (int dr = -1; dr <= 1; ++dr) {
            for (int dc = -1; dc <= 1; ++dc) {
                if (dr == 0 && dc == 0)
                    continue;
                int nr = r + dr;
                int nc = c + dc;
                if (nr < 0 || nr >= size || nc < 0 || nc >= size)
                    continue;
                int state = grid[nr][nc];
                if (state != -2 && state != -1)
                    continue;
                int stepCost = state == -1 ? 1 : 0;
                if (distance[r][c] + stepCost >= distance[nr][nc])
                    continue;
                distance[nr][nc] = distance[r][c] + stepCost;
                if (stepCost == 0)
                    pending.push_front({nr, nc});
                else
                    pending.push_back({nr, nc});
            }
        }
    }

    int minesLeft = totalMines - currentMines;
    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (grid[r][c] == -2 && distance[r][c] > minesLeft)
                return false;
        }
    }

    return true;
}
} // namespace Connected

#endif // CONNECTED_H
