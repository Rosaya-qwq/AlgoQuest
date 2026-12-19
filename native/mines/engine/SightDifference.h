#pragma once
#include <bit>
#include <string>
#include <vector>

namespace SightDifference {
inline constexpr int ruleId = 20;

// Keep the signed difference separate from grid states (-1, -2, -3).
inline bool parse(const std::string& text, int& value) {
    if (text == "0") {
        value = 0;
        return true;
    }
    if (text.size() != 2 || (text[0] != 'V' && text[0] != 'H') || text[1] < '1' || text[1] > '7')
        return false;
    value = (text[0] == 'V' ? 1 : -1) * (text[1] - '0');
    return true;
}

inline bool possibleClue(int r, int c, int size, const std::vector<std::vector<int>>& grid, int difference,
                         int forcedR = -1, int forcedC = -1, int forcedState = -1) {
    if (difference <= -size || difference >= size) return false;
    // Each bit represents a possible number of visible safe cells before a mine or edge.
    auto axis = [&](int dr, int dc) {
        unsigned totals = 1;
        for (int sign : {-1, 1}) {
            unsigned next = 0;
            int distance = 0;
            for (;; ++distance) {
                int y = r + sign * dr * (distance + 1);
                int x = c + sign * dc * (distance + 1);
                if (y < 0 || y >= size || x < 0 || x >= size) {
                    next |= totals << distance;
                    break;
                }
                int state = y == forcedR && x == forcedC ? forcedState : grid[y][x];
                if (state == -1 || state == -2) next |= totals << distance;
                if (state == -2) break;
            }
            totals = next;
        }
        return totals;
    };
    unsigned vertical = axis(1, 0), horizontal = axis(0, 1);
    return difference >= 0 ? (vertical & (horizontal << difference)) != 0
                           : (horizontal & (vertical << -difference)) != 0;
}
}
