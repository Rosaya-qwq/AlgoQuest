#ifndef TRIPLET_H
#define TRIPLET_H

#include "Vanilla.h"
#include <algorithm>
#include <limits>
#include <utility>
#include <vector>

namespace Triplet {

inline bool inBounds(int r, int c, int size) {
    return r >= 0 && r < size && c >= 0 && c < size;
}

inline bool isMineState(int state) {
    return state == -2;
}

inline bool hasThreeMinesInLine(int size, const std::vector<std::vector<int>>& grid) {
    static const int directions[4][2] = {{0, 1}, {1, 0}, {1, 1}, {1, -1}};

    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (!isMineState(grid[r][c]))
                continue;

            for (const auto& dir : directions) {
                int r1 = r + dir[0];
                int c1 = c + dir[1];
                int r2 = r + dir[0] * 2;
                int c2 = c + dir[1] * 2;
                if (inBounds(r2, c2, size) && isMineState(grid[r1][c1]) && isMineState(grid[r2][c2])) {
                    return true;
                }
            }
        }
    }

    return false;
}

inline int maxMinesOnLine(const std::vector<int>& states) {
    const int impossible = std::numeric_limits<int>::min() / 4;
    int best[3] = {0, impossible, impossible};
    for (int state : states) {
        int next[3] = {impossible, impossible, impossible};
        bool canBeSafe = state != -2;
        bool canBeMine = state == -2 || state == -1;
        for (int run = 0; run <= 2; ++run) {
            if (best[run] == impossible)
                continue;
            if (canBeSafe)
                next[0] = std::max(next[0], best[run]);
            if (canBeMine && run < 2)
                next[run + 1] = std::max(next[run + 1], best[run] + 1);
        }
        for (int run = 0; run <= 2; ++run)
            best[run] = next[run];
    }
    return std::max({best[0], best[1], best[2]});
}

inline int directionalMineCapacity(int size, const std::vector<std::vector<int>>& grid, int dr, int dc) {
    int total = 0;
    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            int previousR = r - dr;
            int previousC = c - dc;
            if (inBounds(previousR, previousC, size))
                continue;
            std::vector<int> line;
            for (int nr = r, nc = c; inBounds(nr, nc, size); nr += dr, nc += dc)
                line.push_back(grid[nr][nc]);
            total += maxMinesOnLine(line);
        }
    }
    return total;
}

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int currentMines, int totalMines,
                       int remainingUnrevealed) {
    if (!Vanilla::checkBoard(currentMines, totalMines, remainingUnrevealed)) {
        return false;
    }
    if (hasThreeMinesInLine(size, grid))
        return false;

    int capacity = size * size;
    capacity = std::min(capacity, directionalMineCapacity(size, grid, 0, 1));
    capacity = std::min(capacity, directionalMineCapacity(size, grid, 1, 0));
    capacity = std::min(capacity, directionalMineCapacity(size, grid, 1, 1));
    capacity = std::min(capacity, directionalMineCapacity(size, grid, 1, -1));
    return totalMines <= capacity;
}

inline bool valid(int x, int y, int size, const std::vector<std::vector<int>>& grid) {
    return Vanilla::valid(x, y, size, grid) && !hasThreeMinesInLine(size, grid);
}

inline bool isSolved(int x, int y, int size, const std::vector<std::vector<int>>& grid) {
    return Vanilla::isSolved(x, y, size, grid) && !hasThreeMinesInLine(size, grid);
}

inline bool isLegalPattern(int size, const std::vector<std::vector<int>>& grid,
                           const std::vector<std::pair<int, int>>& cells, int mineMask) {
    auto isMineWithPattern = [&](int r, int c) {
        for (int bit = 0; bit < (int)cells.size(); ++bit) {
            if (cells[bit].first == r && cells[bit].second == c) {
                return (mineMask & (1 << bit)) != 0;
            }
        }
        return isMineState(grid[r][c]);
    };

    static const int directions[4][2] = {{0, 1}, {1, 0}, {1, 1}, {1, -1}};

    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (!isMineWithPattern(r, c))
                continue;

            for (const auto& dir : directions) {
                int r1 = r + dir[0];
                int c1 = c + dir[1];
                int r2 = r + dir[0] * 2;
                int c2 = c + dir[1] * 2;
                if (inBounds(r2, c2, size) && isMineWithPattern(r1, c1) && isMineWithPattern(r2, c2)) {
                    return false;
                }
            }
        }
    }

    return true;
}

} // namespace Triplet

#endif // TRIPLET_H
