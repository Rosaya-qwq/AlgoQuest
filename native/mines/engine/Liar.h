#ifndef LIAR_H
#define LIAR_H

#include <vector>

namespace Liar {

inline bool isLegalValue(int clue, int actualValue) {
    return actualValue == clue - 1 || actualValue == clue + 1;
}

inline bool valid(int x, int y, int size, const std::vector<std::vector<int>>& grid) {
    int clue = grid[x][y];
    if (clue < 0 || clue > 15)
        return true;

    int mines = 0;
    int unknowns = 0;

    for (int dx = -1; dx <= 1; ++dx) {
        for (int dy = -1; dy <= 1; ++dy) {
            if (dx == 0 && dy == 0)
                continue;
            int nx = x + dx;
            int ny = y + dy;
            if (nx >= 0 && nx < size && ny >= 0 && ny < size) {
                if (grid[nx][ny] == -2)
                    mines++;
                else if (grid[nx][ny] == -1)
                    unknowns++;
            }
        }
    }

    for (int value = mines; value <= mines + unknowns; ++value) {
        if (isLegalValue(clue, value))
            return true;
    }
    return false;
}

inline bool isSolved(int x, int y, int size, const std::vector<std::vector<int>>& grid) {
    int clue = grid[x][y];
    if (clue < 0 || clue > 15)
        return true;

    int mines = 0;
    for (int dx = -1; dx <= 1; ++dx) {
        for (int dy = -1; dy <= 1; ++dy) {
            if (dx == 0 && dy == 0)
                continue;
            int nx = x + dx;
            int ny = y + dy;
            if (nx >= 0 && nx < size && ny >= 0 && ny < size) {
                if (grid[nx][ny] == -2)
                    mines++;
            }
        }
    }
    return isLegalValue(clue, mines);
}

} // namespace Liar

#endif // LIAR_H
