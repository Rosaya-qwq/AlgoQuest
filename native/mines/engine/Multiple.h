#ifndef MULTIPLE_H
#define MULTIPLE_H

#include <vector>

namespace Multiple {

// (0, 0) is uncolored. Chessboard coloring means it's colored if (x + y) is odd.
inline int getMineWeight(int r, int c) {
    return ((r + c) % 2 != 0) ? 2 : 1;
}

// Validates if the clue at (r, c) can still be satisfied with weighted mines.
inline bool valid(int r, int c, int size, const std::vector<std::vector<int>>& grid) {
    int clue = grid[r][c];
    if (clue < 0 || clue > 15)
        return true;

    int currentSum = 0;
    int maxPossibleSum = 0;

    for (int dx = -1; dx <= 1; ++dx) {
        for (int dy = -1; dy <= 1; ++dy) {
            if (dx == 0 && dy == 0)
                continue;
            int nx = r + dx;
            int ny = c + dy;
            if (nx >= 0 && nx < size && ny >= 0 && ny < size) {
                int weight = getMineWeight(nx, ny);
                if (grid[nx][ny] == -2) { // MINE
                    currentSum += weight;
                    maxPossibleSum += weight;
                } else if (grid[nx][ny] == -1) { // UNREVEALED
                    maxPossibleSum += weight;
                }
            }
        }
    }

    if (currentSum > clue)
        return false;
    if (maxPossibleSum < clue)
        return false;

    return true;
}

// Checks if the weighted clues are EXACTLY satisfied.
inline bool isSolved(int r, int c, int size, const std::vector<std::vector<int>>& grid) {
    int clue = grid[r][c];
    if (clue < 0 || clue > 15)
        return true;

    int currentSum = 0;
    for (int dx = -1; dx <= 1; ++dx) {
        for (int dy = -1; dy <= 1; ++dy) {
            if (dx == 0 && dy == 0)
                continue;
            int nx = r + dx;
            int ny = c + dy;
            if (nx >= 0 && nx < size && ny >= 0 && ny < size) {
                if (grid[nx][ny] == -2) {
                    currentSum += getMineWeight(nx, ny);
                }
            }
        }
    }
    return currentSum == clue;
}

} // namespace Multiple

#endif // MULTIPLE_H
