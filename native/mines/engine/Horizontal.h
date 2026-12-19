#pragma once
#include <vector>

namespace Horizontal {
inline constexpr int ruleId = 17;

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int target) {
    int capacity = 0;
    for (const auto& row : grid) {
        int run = 0;
        for (int c = 0; c < size; ++c) {
            const bool leftMine = c > 0 && row[c - 1] == -2;
            const bool rightMine = c + 1 < size && row[c + 1] == -2;
            if (row[c] == -2 && leftMine) return false;
            if (row[c] == -1 && !leftMine && !rightMine) {
                // Every other cell of an uninterrupted available run can hold a mine.
                capacity += (++run % 2);
            } else {
                run = 0;
                capacity += row[c] == -2;
            }
        }
    }
    return capacity >= target;
}
}
