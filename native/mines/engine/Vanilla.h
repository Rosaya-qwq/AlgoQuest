#ifndef VANILLA_H
#define VANILLA_H

#include <vector>

namespace Vanilla {

inline bool checkBoard(int currentMines, int totalMines, int remainingUnrevealed) {
    if (currentMines > totalMines)
        return false;
    if (currentMines + remainingUnrevealed < totalMines)
        return false;
    return true;
}

inline bool valid(int r, int c, int size, const std::vector<std::vector<int>>& grid) {
    int clue = grid[r][c];
    if (clue < 0 || clue > 15)
        return true;

    int mines = 0;
    int unknowns = 0;

    for (int dx = -1; dx <= 1; ++dx) {
        for (int dy = -1; dy <= 1; ++dy) {
            if (dx == 0 && dy == 0)
                continue;
            int nx = r + dx;
            int ny = c + dy;
            if (nx >= 0 && nx < size && ny >= 0 && ny < size) {
                if (grid[nx][ny] == -2)
                    mines++;
                else if (grid[nx][ny] == -1)
                    unknowns++;
            }
        }
    }

    if (mines > clue)
        return false;
    if (mines + unknowns < clue)
        return false;

    return true;
}

inline bool isSolved(int r, int c, int size, const std::vector<std::vector<int>>& grid) {
    int clue = grid[r][c];
    if (clue < 0 || clue > 15)
        return true;

    int mines = 0;
    for (int dx = -1; dx <= 1; ++dx) {
        for (int dy = -1; dy <= 1; ++dy) {
            if (dx == 0 && dy == 0)
                continue;
            int nx = r + dx;
            int ny = c + dy;
            if (nx >= 0 && nx < size && ny >= 0 && ny < size) {
                if (grid[nx][ny] == -2)
                    mines++;
            }
        }
    }
    return mines == clue;
}

} // namespace Vanilla

#endif // VANILLA_H
