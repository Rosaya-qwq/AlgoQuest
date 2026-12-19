#ifndef OUTSIDE_H
#define OUTSIDE_H

#include "Vanilla.h"
#include <deque>
#include <limits>
#include <queue>
#include <utility>
#include <vector>

namespace Outside {

constexpr int UNREVEALED_STATE = -1;
constexpr int MINE_STATE = -2;

inline bool isConfirmedSafe(int state) {
    return state != UNREVEALED_STATE && state != MINE_STATE;
}

inline bool hasDiagonalCrossing(int size, const std::vector<std::vector<int>>& grid) {
    for (int r = 0; r + 1 < size; ++r) {
        for (int c = 0; c + 1 < size; ++c) {
            int topLeft = grid[r][c];
            int topRight = grid[r][c + 1];
            int bottomLeft = grid[r + 1][c];
            int bottomRight = grid[r + 1][c + 1];

            bool mainDiagonalMines = topLeft == MINE_STATE && bottomRight == MINE_STATE &&
                                     isConfirmedSafe(topRight) && isConfirmedSafe(bottomLeft);
            bool antiDiagonalMines = topRight == MINE_STATE && bottomLeft == MINE_STATE &&
                                     isConfirmedSafe(topLeft) && isConfirmedSafe(bottomRight);
            if (mainDiagonalMines || antiDiagonalMines)
                return true;
        }
    }
    return false;
}

template <typename CanTraverse>
inline void floodFourWay(int startR, int startC, int size, const std::vector<std::vector<int>>& grid,
                         std::vector<std::vector<bool>>& visited, CanTraverse canTraverse) {
    static const int directions[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
    std::queue<std::pair<int, int>> pending;
    visited[startR][startC] = true;
    pending.push({startR, startC});

    while (!pending.empty()) {
        auto [r, c] = pending.front();
        pending.pop();
        for (const auto& direction : directions) {
            int nr = r + direction[0];
            int nc = c + direction[1];
            if (nr < 0 || nr >= size || nc < 0 || nc >= size || visited[nr][nc] ||
                !canTraverse(grid[nr][nc])) {
                continue;
            }
            visited[nr][nc] = true;
            pending.push({nr, nc});
        }
    }
}

// All confirmed safe cells must still be able to join through safe or unrevealed cells.
inline bool safeRegionCanStillConnect(int size, const std::vector<std::vector<int>>& grid) {
    int startR = -1;
    int startC = -1;
    for (int r = 0; r < size && startR == -1; ++r) {
        for (int c = 0; c < size; ++c) {
            if (isConfirmedSafe(grid[r][c])) {
                startR = r;
                startC = c;
                break;
            }
        }
    }
    if (startR == -1)
        return true;

    std::vector<std::vector<bool>> visited(size, std::vector<bool>(size, false));
    floodFourWay(startR, startC, size, grid, visited,
                 [](int state) { return state != MINE_STATE; });

    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (isConfirmedSafe(grid[r][c]) && !visited[r][c])
                return false;
        }
    }
    return true;
}

// Flood inward from every boundary cell that could be a mine. Every confirmed mine
// must be reachable, possibly through cells that have not been decided yet.
inline bool everyMineCanStillReachOutside(int size, const std::vector<std::vector<int>>& grid) {
    std::vector<std::vector<bool>> visited(size, std::vector<bool>(size, false));
    std::queue<std::pair<int, int>> pending;

    auto addBoundaryCell = [&](int r, int c) {
        if (!visited[r][c] && !isConfirmedSafe(grid[r][c])) {
            visited[r][c] = true;
            pending.push({r, c});
        }
    };
    for (int i = 0; i < size; ++i) {
        addBoundaryCell(0, i);
        addBoundaryCell(size - 1, i);
        addBoundaryCell(i, 0);
        addBoundaryCell(i, size - 1);
    }

    static const int directions[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
    while (!pending.empty()) {
        auto [r, c] = pending.front();
        pending.pop();
        for (const auto& direction : directions) {
            int nr = r + direction[0];
            int nc = c + direction[1];
            if (nr < 0 || nr >= size || nc < 0 || nc >= size || visited[nr][nc] ||
                isConfirmedSafe(grid[nr][nc])) {
                continue;
            }
            visited[nr][nc] = true;
            pending.push({nr, nc});
        }
    }

    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (grid[r][c] == MINE_STATE && !visited[r][c])
                return false;
        }
    }
    return true;
}

// A path through an undecided cell must spend one unit of the corresponding
// remaining mine/safe budget. The shortest such path is a necessary lower
// bound for every completion, even though paths may share undecided cells.
inline bool connectionBudgetsPossible(int size, const std::vector<std::vector<int>>& grid,
                                      int remainingMines, int remainingSafes) {
    const int infinity = std::numeric_limits<int>::max() / 4;
    auto shortestCosts = [&](bool mines, bool startAtBoundary) {
        std::vector<std::vector<int>> distance(size, std::vector<int>(size, infinity));
        std::deque<std::pair<int, int>> pending;
        auto traversable = [&](int state) {
            return mines ? !isConfirmedSafe(state) : state != MINE_STATE;
        };
        auto add = [&](int r, int c, int cost) {
            if (!traversable(grid[r][c]) || cost >= distance[r][c])
                return;
            distance[r][c] = cost;
            if (cost == 0)
                pending.push_front({r, c});
            else
                pending.push_back({r, c});
        };
        if (startAtBoundary) {
            for (int r = 0; r < size; ++r)
                for (int c = 0; c < size; ++c)
                    if (r == 0 || c == 0 || r == size - 1 || c == size - 1)
                        add(r, c, grid[r][c] == UNREVEALED_STATE ? 1 : 0);
        } else {
            bool foundRoot = false;
            for (int r = 0; r < size && !foundRoot; ++r) {
                for (int c = 0; c < size; ++c) {
                    if (isConfirmedSafe(grid[r][c])) {
                        add(r, c, 0);
                        foundRoot = true;
                        break;
                    }
                }
            }
        }
        static const int directions[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
        while (!pending.empty()) {
            auto [r, c] = pending.front();
            pending.pop_front();
            for (const auto& direction : directions) {
                int nr = r + direction[0], nc = c + direction[1];
                if (nr < 0 || nr >= size || nc < 0 || nc >= size || !traversable(grid[nr][nc]))
                    continue;
                int cost = distance[r][c] + (grid[nr][nc] == UNREVEALED_STATE);
                if (cost >= distance[nr][nc])
                    continue;
                distance[nr][nc] = cost;
                if (grid[nr][nc] == UNREVEALED_STATE)
                    pending.push_back({nr, nc});
                else
                    pending.push_front({nr, nc});
            }
        }
        return distance;
    };

    auto mineDistance = shortestCosts(true, true);
    auto safeDistance = shortestCosts(false, false);
    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (grid[r][c] == MINE_STATE && mineDistance[r][c] > remainingMines)
                return false;
            if (isConfirmedSafe(grid[r][c]) && safeDistance[r][c] > remainingSafes)
                return false;
        }
    }
    return true;
}

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int currentMines, int totalMines,
                       int remainingUnrevealed) {
    if (!Vanilla::checkBoard(currentMines, totalMines, remainingUnrevealed))
        return false;

    // A 2x2 checkerboard would require the safe connection and the two mine-to-outside
    // connections to cross. No completion can repair it, even while other cells are unknown.
    if (hasDiagonalCrossing(size, grid))
        return false;

    if (!safeRegionCanStillConnect(size, grid) || !everyMineCanStillReachOutside(size, grid))
        return false;
    int remainingMines = totalMines - currentMines;
    int remainingSafes = remainingUnrevealed - remainingMines;
    // A budget of more than one row is rarely binding; defer the extra
    // shortest-path work until a branch is close to exhausting either side.
    if (remainingMines > size && remainingSafes > size)
        return true;
    return connectionBudgetsPossible(size, grid, remainingMines, remainingSafes);
}

} // namespace Outside

#endif // OUTSIDE_H
