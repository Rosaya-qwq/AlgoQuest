#ifndef WALL_H
#define WALL_H

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <string>
#include <utility>
#include <vector>

namespace Wall {

inline bool parseClue(const std::string& clueText, std::vector<int>& groups, int& totalMines) {
    groups.clear();
    totalMines = 0;

    if (clueText == "0")
        return true;
    if (clueText.empty())
        return false;

    for (char ch : clueText) {
        if (!std::isdigit((unsigned char)ch))
            return false;

        int groupSize = ch - '0';
        if (groupSize <= 0)
            return false;

        groups.push_back(groupSize);
        totalMines += groupSize;
    }

    if (totalMines > 8)
        return false;

    std::sort(groups.begin(), groups.end());
    return true;
}

inline std::string formatGroups(const std::vector<int>& groups) {
    if (groups.empty())
        return "0";

    std::string clueText;
    for (int groupSize : groups) {
        clueText += (char)('0' + groupSize);
    }
    return clueText;
}

inline std::vector<int> getGroupsFromPattern(const std::vector<std::pair<int, int>>& cells, int mineMask) {
    std::vector<int> groups;
    std::vector<bool> visited(cells.size(), false);

    for (int i = 0; i < (int)cells.size(); ++i) {
        if (visited[i] || !(mineMask & (1 << i)))
            continue;

        int groupSize = 0;
        std::vector<int> stack = {i};
        visited[i] = true;

        while (!stack.empty()) {
            int current = stack.back();
            stack.pop_back();
            ++groupSize;

            for (int next = 0; next < (int)cells.size(); ++next) {
                if (visited[next] || !(mineMask & (1 << next)))
                    continue;

                int dr = std::abs(cells[current].first - cells[next].first);
                int dc = std::abs(cells[current].second - cells[next].second);
                if (dr + dc == 1) {
                    visited[next] = true;
                    stack.push_back(next);
                }
            }
        }

        groups.push_back(groupSize);
    }

    std::sort(groups.begin(), groups.end());
    return groups;
}

inline bool matchesPattern(const std::vector<int>& expectedGroups, const std::vector<std::pair<int, int>>& cells,
                           int mineMask) {
    return getGroupsFromPattern(cells, mineMask) == expectedGroups;
}

inline bool valid(int r, int c, int size, const std::vector<std::vector<int>>& grid,
                  const std::vector<int>& expectedGroups) {
    std::vector<std::pair<int, int>> cells;
    int fixedMineMask = 0;
    int unknownMask = 0;

    for (int dr = -1; dr <= 1; ++dr) {
        for (int dc = -1; dc <= 1; ++dc) {
            if (dr == 0 && dc == 0)
                continue;

            int nr = r + dr;
            int nc = c + dc;
            if (nr < 0 || nr >= size || nc < 0 || nc >= size)
                continue;

            int bit = (int)cells.size();
            cells.push_back({nr, nc});

            if (grid[nr][nc] == -2)
                fixedMineMask |= (1 << bit);
            else if (grid[nr][nc] == -1)
                unknownMask |= (1 << bit);
        }
    }

    int stateCount = 1 << (int)cells.size();
    for (int mask = 0; mask < stateCount; ++mask) {
        if ((mask & fixedMineMask) != fixedMineMask)
            continue;
        if ((mask & ~unknownMask & ~fixedMineMask) != 0)
            continue;
        if (matchesPattern(expectedGroups, cells, mask))
            return true;
    }

    return false;
}

inline bool isSolved(int r, int c, int size, const std::vector<std::vector<int>>& grid,
                     const std::vector<int>& expectedGroups) {
    std::vector<std::pair<int, int>> cells;
    int mineMask = 0;

    for (int dr = -1; dr <= 1; ++dr) {
        for (int dc = -1; dc <= 1; ++dc) {
            if (dr == 0 && dc == 0)
                continue;

            int nr = r + dr;
            int nc = c + dc;
            if (nr < 0 || nr >= size || nc < 0 || nc >= size)
                continue;

            int bit = (int)cells.size();
            cells.push_back({nr, nc});
            if (grid[nr][nc] == -2)
                mineMask |= (1 << bit);
        }
    }

    return matchesPattern(expectedGroups, cells, mineMask);
}

} // namespace Wall

#endif // WALL_H
