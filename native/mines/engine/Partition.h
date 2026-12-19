#ifndef PARTITION_H
#define PARTITION_H

#include <utility>
#include <vector>

namespace Partition {

// A complete interior neighborhood is a cycle. Missing off-board positions
// are non-mines and therefore break the cycle at edges and corners.
inline int clueValue(int r, int c, int size, const std::vector<std::pair<int, int>>& cells, int mineMask) {
    static const int ring[8][2] = {
        {-1, -1}, {-1, 0}, {-1, 1}, {0, 1}, {1, 1}, {1, 0}, {1, -1}, {0, -1}};
    bool mine[8]{};
    for (int pos = 0; pos < 8; ++pos) {
        int nr = r + ring[pos][0], nc = c + ring[pos][1];
        if (nr < 0 || nr >= size || nc < 0 || nc >= size)
            continue;
        for (int bit = 0; bit < (int)cells.size(); ++bit) {
            if (cells[bit] == std::pair<int, int>{nr, nc}) {
                mine[pos] = (mineMask & (1 << bit)) != 0;
                break;
            }
        }
    }
    int groups = 0;
    for (int pos = 0; pos < 8; ++pos)
        groups += mine[pos] && !mine[(pos + 7) % 8];
    if (groups == 0) {
        for (bool occupied : mine)
            if (occupied)
                return 1;
    }
    return groups;
}

} // namespace Partition
#endif
