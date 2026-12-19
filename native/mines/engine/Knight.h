#pragma once
#include <utility>
#include <vector>

namespace Knight {
inline constexpr int ruleId = 15;
inline constexpr int jumps[][2] = {
    {-2, -1}, {-2, 1}, {-1, -2}, {-1, 2}, {1, -2}, {1, 2}, {2, -1}, {2, 1}
};

inline std::vector<std::pair<int, int>> neighbors(int r, int c, int size) {
    std::vector<std::pair<int, int>> cells;
    for (const auto& jump : jumps) {
        int nr = r + jump[0], nc = c + jump[1];
        if (nr >= 0 && nr < size && nc >= 0 && nc < size)
            cells.emplace_back(nr, nc);
    }
    return cells;
}
}
