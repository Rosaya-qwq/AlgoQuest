#pragma once
#include <vector>

namespace Battleship {
inline constexpr int ruleId = 22;

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int target) {
    // A bend or branch necessarily contains a diagonal pair. With those
    // excluded every component is straight, so bounding its length suffices.
    int capacity = 0;
    for (int r = 0; r < size; ++r) {
        int run = 0;
        for (int c = 0; c < size; ++c) {
            bool mine = grid[r][c] == -2;
            run = mine ? run + 1 : 0;
            if (!mine && grid[r][c] != -1) continue;
            bool diagonal = false;
            for (int y : {r-1, r+1}) {
                if (y < 0 || y >= size) continue;
                diagonal |= (c && grid[y][c-1] == -2) || (c+1 < size && grid[y][c+1] == -2);
            }
            if (mine && (diagonal || run > 4)) return false;
            if (mine && r >= 4 && grid[r-1][c] == -2 && grid[r-2][c] == -2 &&
                grid[r-3][c] == -2 && grid[r-4][c] == -2) return false;
            capacity += !diagonal;
        }
    }
    return capacity >= target;
}
}
