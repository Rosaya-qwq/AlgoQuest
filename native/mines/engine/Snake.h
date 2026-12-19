#ifndef SNAKE_H
#define SNAKE_H

#include "Vanilla.h"
#include <deque>
#include <limits>
#include <queue>
#include <utility>
#include <vector>

namespace Snake {

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int currentMines,
                       int totalMines, int remainingUnrevealed) {
    if (!Vanilla::checkBoard(currentMines, totalMines, remainingUnrevealed))
        return false;
    static const int dirs[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
    int startR = -1, startC = -1, confirmedEndpoints = 0;
    int knownByColor[2] = {0, 0}, unknownByColor[2] = {0, 0};
    int fixedEndpoints[2] = {0, 0};
    std::vector<std::vector<int>> degree(size, std::vector<int>(size, 0));
    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (grid[r][c] == -1)
                ++unknownByColor[(r + c) & 1];
            if (grid[r][c] != -2)
                continue;
            ++knownByColor[(r + c) & 1];
            if (startR < 0) {
                startR = r;
                startC = c;
            }
            int mineNeighbors = 0, possibleNeighbors = 0;
            for (const auto& dir : dirs) {
                int nr = r + dir[0], nc = c + dir[1];
                if (nr < 0 || nr >= size || nc < 0 || nc >= size)
                    continue;
                mineNeighbors += grid[nr][nc] == -2;
                possibleNeighbors += grid[nr][nc] == -2 || grid[nr][nc] == -1;
            }
            if (mineNeighbors > 2 || (totalMines > 1 && possibleNeighbors == 0))
                return false;
            degree[r][c] = mineNeighbors;
            if (totalMines > 1 &&
                ((mineNeighbors == 1 && possibleNeighbors == 1) ||
                 (mineNeighbors == 0 && possibleNeighbors == 1)))
                ++fixedEndpoints[(r + c) & 1];
            if (remainingUnrevealed == 0 && mineNeighbors == 1)
                ++confirmedEndpoints;
            if (remainingUnrevealed == 0 && totalMines > 1 && mineNeighbors == 0)
                return false;
        }
    }
    if (fixedEndpoints[0] + fixedEndpoints[1] > 2)
        return false;
    // A four-connected path alternates checkerboard colors. For odd length,
    // both endpoints have the majority color; for even length they differ.
    auto colorCapacity = [&](int firstTarget) {
        int target[2] = {firstTarget, totalMines - firstTarget};
        return knownByColor[0] <= target[0] && target[0] <= knownByColor[0] + unknownByColor[0] &&
               knownByColor[1] <= target[1] && target[1] <= knownByColor[1] + unknownByColor[1];
    };
    if (totalMines % 2 == 0) {
        if (!colorCapacity(totalMines / 2) || fixedEndpoints[0] > 1 || fixedEndpoints[1] > 1)
            return false;
    } else {
        bool colorZeroEnds = fixedEndpoints[1] == 0 && colorCapacity(totalMines / 2 + 1);
        bool colorOneEnds = fixedEndpoints[0] == 0 && colorCapacity(totalMines / 2);
        if (!colorZeroEnds && !colorOneEnds)
            return false;
    }
    if (startR < 0)
        return true;

    // A cycle of confirmed mines cannot be turned into a non-branching path
    // by assigning more cells; each vertex already has both links occupied.
    std::vector<std::vector<bool>> cycleSeen(size, std::vector<bool>(size, false));
    for (int sr = 0; sr < size; ++sr) {
        for (int sc = 0; sc < size; ++sc) {
            if (grid[sr][sc] != -2 || cycleSeen[sr][sc])
                continue;
            int vertices = 0, degrees = 0;
            std::queue<std::pair<int, int>> component;
            component.push({sr, sc});
            cycleSeen[sr][sc] = true;
            while (!component.empty()) {
                auto [r, c] = component.front();
                component.pop();
                ++vertices;
                for (const auto& dir : dirs) {
                    int nr = r + dir[0], nc = c + dir[1];
                    if (nr < 0 || nr >= size || nc < 0 || nc >= size || grid[nr][nc] != -2)
                        continue;
                    ++degrees;
                    if (!cycleSeen[nr][nc]) {
                        cycleSeen[nr][nc] = true;
                        component.push({nr, nc});
                    }
                }
            }
            if (vertices > 1 && degrees == 2 * vertices)
                return false;
        }
    }

    // Confirmed mines must remain connectible using only confirmed or undecided cells.
    std::vector<std::vector<bool>> seen(size, std::vector<bool>(size, false));
    std::queue<std::pair<int, int>> pending;
    pending.push({startR, startC});
    seen[startR][startC] = true;
    while (!pending.empty()) {
        auto [r, c] = pending.front();
        pending.pop();
        for (const auto& dir : dirs) {
            int nr = r + dir[0], nc = c + dir[1];
            if (nr < 0 || nr >= size || nc < 0 || nc >= size || seen[nr][nc] ||
                (grid[nr][nc] != -2 && grid[nr][nc] != -1))
                continue;
            seen[nr][nc] = true;
            pending.push({nr, nc});
        }
    }
    for (int r = 0; r < size; ++r)
        for (int c = 0; c < size; ++c)
            if (grid[r][c] == -2 && !seen[r][c])
                return false;

    // A connection to an already saturated mine (degree 2) cannot be added.
    // A zero-one BFS gives a necessary lower bound on the unknown mines needed
    // to reach every confirmed mine from the first confirmed component.
    const int infinity = std::numeric_limits<int>::max() / 4;
    std::vector<std::vector<int>> distance(size, std::vector<int>(size, infinity));
    std::deque<std::pair<int, int>> deque;
    distance[startR][startC] = 0;
    deque.push_front({startR, startC});
    while (!deque.empty()) {
        auto [r, c] = deque.front();
        deque.pop_front();
        for (const auto& dir : dirs) {
            int nr = r + dir[0], nc = c + dir[1];
            if (nr < 0 || nr >= size || nc < 0 || nc >= size)
                continue;
            int state = grid[nr][nc];
            if (state != -2 && state != -1)
                continue;
            if ((grid[r][c] == -2 && degree[r][c] == 2 && state == -1) ||
                (state == -2 && degree[nr][nc] == 2 && grid[r][c] == -1))
                continue;
            int cost = state == -1 ? 1 : 0;
            if (distance[r][c] + cost >= distance[nr][nc])
                continue;
            distance[nr][nc] = distance[r][c] + cost;
            if (cost)
                deque.push_back({nr, nc});
            else
                deque.push_front({nr, nc});
        }
    }
    int minesLeft = totalMines - currentMines;
    for (int r = 0; r < size; ++r)
        for (int c = 0; c < size; ++c)
            if (grid[r][c] == -2 && distance[r][c] > minesLeft)
                return false;

    if (remainingUnrevealed == 0 && totalMines > 1)
        return confirmedEndpoints == 2; // A snake is a path, not a closed loop.
    return true;
}

} // namespace Snake
#endif
