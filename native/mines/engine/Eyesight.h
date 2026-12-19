#ifndef EYESIGHT_H
#define EYESIGHT_H

#include <cstdint>
#include <utility>
#include <vector>

namespace Eyesight {

inline std::vector<std::pair<int, int>> rayCells(int r, int c, int size) {
    std::vector<std::pair<int, int>> cells;
    static const int dirs[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
    for (const auto& dir : dirs) {
        for (int nr = r + dir[0], nc = c + dir[1]; nr >= 0 && nr < size && nc >= 0 && nc < size;
             nr += dir[0], nc += dir[1])
            cells.push_back({nr, nc});
    }
    return cells;
}

inline bool possibleClue(int r, int c, int size, const std::vector<std::vector<int>>& grid, int clue,
                         int forcedR = -1, int forcedC = -1, int forcedState = -1) {
    if (clue < 1 || clue > 4 * size - 3)
        return false;
    static const int dirs[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
    // A size <= 16 board fits all possible sight totals into one 64-bit word.
    // Each ray contributes a set of possible visible lengths; shifting and OR
    // combines the four independent rays exactly, without vector allocations.
    if (size <= 16) {
        std::uint64_t totals = std::uint64_t{1} << 1;
        std::uint64_t relevant = (std::uint64_t{1} << (clue + 1)) - 1;
        for (const auto& dir : dirs) {
            std::uint64_t lengths = 0;
            int length = 0;
            bool blocked = false;
            for (int nr = r + dir[0], nc = c + dir[1]; nr >= 0 && nr < size && nc >= 0 && nc < size;
                 nr += dir[0], nc += dir[1]) {
                int state = (nr == forcedR && nc == forcedC) ? forcedState : grid[nr][nc];
                if (state == -2) {
                    lengths |= std::uint64_t{1} << length;
                    blocked = true;
                    break;
                }
                if (state == -1)
                    lengths |= std::uint64_t{1} << length;
                ++length;
            }
            if (!blocked)
                lengths |= std::uint64_t{1} << length;
            std::uint64_t next = 0;
            for (int visible = 0; visible < size; ++visible)
                if (lengths & (std::uint64_t{1} << visible))
                    next |= totals << visible;
            totals = next & relevant;
            if (!totals)
                return false;
        }
        return (totals & (std::uint64_t{1} << clue)) != 0;
    }

    // Generic fallback for boards larger than the supported game sizes.
    std::vector<bool> totals(4 * size, false);
    totals[1] = true; // The clue cell itself is visible once.
    for (const auto& dir : dirs) {
        std::vector<bool> lengths(size, false);
        int length = 0;
        bool canContinue = true;
        for (int nr = r + dir[0], nc = c + dir[1]; nr >= 0 && nr < size && nc >= 0 && nc < size;
             nr += dir[0], nc += dir[1]) {
            if (!canContinue)
                break;
            int state = (nr == forcedR && nc == forcedC) ? forcedState : grid[nr][nc];
            if (state == -2) {
                lengths[length] = true;
                canContinue = false;
            } else if (state == -1) {
                lengths[length] = true; // This unknown may be the first blocker.
                ++length;                // Or it may be safe and sight continues.
            } else {
                ++length;
            }
        }
        if (canContinue)
            lengths[length] = true;
        std::vector<bool> next(totals.size(), false);
        for (int sum = 0; sum < (int)totals.size(); ++sum)
            if (totals[sum])
                for (int visible = 0; visible < size; ++visible)
                    if (lengths[visible] && sum + visible < (int)next.size())
                        next[sum + visible] = true;
        totals = std::move(next);
    }
    return totals[clue];
}

} // namespace Eyesight
#endif
