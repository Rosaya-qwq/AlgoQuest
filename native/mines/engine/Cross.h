#ifndef CROSS_H
#define CROSS_H

#include <utility>
#include <vector>

namespace Cross {

inline std::vector<std::pair<int, int>> neighbors(int r, int c, int size, int radius = 2) {
    std::vector<std::pair<int, int>> cells;
    for (int distance = 1; distance <= radius; ++distance) {
        for (const auto& direction : std::vector<std::pair<int, int>>{{-1, 0}, {0, -1}, {0, 1}, {1, 0}}) {
            int nr = r + direction.first * distance;
            int nc = c + direction.second * distance;
            if (nr >= 0 && nr < size && nc >= 0 && nc < size)
                cells.push_back({nr, nc});
        }
    }
    return cells;
}

} // namespace Cross
#endif
