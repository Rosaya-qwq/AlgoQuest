#pragma once
#include "Knight.h"

namespace AntiKnight {
inline constexpr int ruleId = 16;

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int target) {
    int capacity = 0;
    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (grid[r][c] != -1 && grid[r][c] != -2) continue;
            bool blocked = false;
            for (const auto& jump : Knight::jumps) {
                int nr = r + jump[0], nc = c + jump[1];
                if (nr >= 0 && nr < size && nc >= 0 && nc < size && grid[nr][nc] == -2) {
                    blocked = true;
                    break;
                }
            }
            if (blocked && grid[r][c] == -2) return false;
            capacity += !blocked;
        }
    }
    return capacity >= target;
}
}
