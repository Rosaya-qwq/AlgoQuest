#pragma once
#include <algorithm>
#include <bit>
#include <cstdint>
#include <vector>

namespace RequiredTriplet {
inline constexpr int ruleId = 23;
using Mask = std::uint64_t;

inline const std::vector<Mask>& segments(int size) {
    static const auto bySize = [] {
        std::vector<std::vector<Mask>> result(9);
        for (int n = 3; n <= 8; ++n) {
            for (int r = 0; r < n; ++r) for (int c = 0; c < n; ++c) {
                for (auto [dr, dc] : {std::pair{1, 0}, {0, 1}, {1, 1}, {1, -1}}) {
                    if (r + 2*dr >= n || c + 2*dc < 0 || c + 2*dc >= n) continue;
                    int start = r*n + c, step = dr*n + dc;
                    result[n].push_back((Mask{1} << start) | (Mask{1} << (start+step)) |
                                        (Mask{1} << (start+2*step)));
                }
            }
        }
        return result;
    }();
    return bySize.at(size);
}

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int remaining) {
    Mask mines = 0, available = 0;
    for (int r = 0; r < size; ++r) for (int c = 0; c < size; ++c) {
        Mask cell = Mask{1} << (r*size+c);
        if (grid[r][c] == -2) mines |= cell;
        if (grid[r][c] == -1) available |= cell;
    }
    Mask covered = 0;
    for (Mask triple : segments(size)) {
        if ((triple & ~(mines | available)) == 0 && std::popcount(triple & available) <= remaining)
            covered |= triple;
    }
    return !(mines & ~covered) && std::popcount(available & covered) >= remaining;
}
}
