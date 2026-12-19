#ifndef NEGATION_H
#define NEGATION_H

#include <cstdlib>
#include <utility>
#include <vector>

namespace Negation {

inline int clueValue(const std::vector<std::pair<int, int>>& cells, int mineMask) {
    int colored = 0, uncolored = 0;
    for (int bit = 0; bit < (int)cells.size(); ++bit) {
        if (!(mineMask & (1 << bit)))
            continue;
        if ((cells[bit].first + cells[bit].second) % 2)
            ++colored;
        else
            ++uncolored;
    }
    return std::abs(colored - uncolored);
}

} // namespace Negation
#endif
