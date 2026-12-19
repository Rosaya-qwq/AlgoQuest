#ifndef DUAL_H
#define DUAL_H

#include "Vanilla.h"
#include <algorithm>
#include <vector>

namespace Dual {

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int currentMines,
                       int totalMines, int remainingUnrevealed) {
    if (!Vanilla::checkBoard(currentMines, totalMines, remainingUnrevealed) || totalMines % 2)
        return false;
    std::vector<std::vector<int>> candidates;
    static const int dirs[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
    for (int r = 0; r < size; ++r) {
        for (int c = 0; c < size; ++c) {
            if (grid[r][c] != -2)
                continue;
            int partners = 0;
            for (const auto& dir : dirs) {
                int nr = r + dir[0], nc = c + dir[1];
                if (nr < 0 || nr >= size || nc < 0 || nc >= size)
                    continue;
                partners += grid[nr][nc] == -2;
            }
            if (partners > 1)
                return false;
            if (partners == 0) {
                std::vector<int> choices;
                for (const auto& dir : dirs) {
                    int nr = r + dir[0], nc = c + dir[1];
                    if (nr < 0 || nr >= size || nc < 0 || nc >= size || grid[nr][nc] != -1)
                        continue;
                    // A partner cannot also touch another already known mine:
                    // that would create a three-cell (or larger) component.
                    bool touchesOtherMine = false;
                    for (const auto& next : dirs) {
                        int rr = nr + next[0], cc = nc + next[1];
                        if (rr >= 0 && rr < size && cc >= 0 && cc < size &&
                            grid[rr][cc] == -2 && (rr != r || cc != c)) {
                            touchesOtherMine = true;
                            break;
                        }
                    }
                    if (!touchesOtherMine)
                        choices.push_back(nr * size + nc);
                }
                if (choices.empty())
                    return false;
                candidates.push_back(std::move(choices));
            }
        }
    }
    if ((int)candidates.size() > totalMines - currentMines)
        return false;

    // Each isolated known mine needs a distinct unknown partner. Hall's
    // condition is checked by a tiny bipartite matching (at most size^2 cells).
    std::sort(candidates.begin(), candidates.end(),
              [](const auto& a, const auto& b) { return a.size() < b.size(); });
    std::vector<int> owner(size * size, -1);
    for (int mine = 0; mine < (int)candidates.size(); ++mine) {
        std::vector<char> seen(size * size, 0);
        auto augment = [&](auto&& self, int index) -> bool {
            for (int cell : candidates[index]) {
                if (seen[cell])
                    continue;
                seen[cell] = 1;
                if (owner[cell] < 0 || self(self, owner[cell])) {
                    owner[cell] = index;
                    return true;
                }
            }
            return false;
        };
        if (!augment(augment, mine))
            return false;
    }
    return true;
}

} // namespace Dual
#endif
