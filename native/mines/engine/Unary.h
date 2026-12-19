#pragma once
#include <vector>

namespace Unary {
inline constexpr int ruleId = 21;
inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid) {
    for (int r = 0; r < size; ++r)
        for (int c = 0; c < size; ++c)
            if (grid[r][c] == -2 && ((r && grid[r-1][c] == -2) || (c && grid[r][c-1] == -2)))
                return false;
    return true;
}
}
