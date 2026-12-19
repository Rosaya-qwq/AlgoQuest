#ifndef BALANCE_H
#define BALANCE_H

#include "Vanilla.h"
#include <vector>

namespace Balance {

inline bool checkBoard(int size, const std::vector<std::vector<int>>& grid, int currentMines,
                       int totalMines, int remainingUnrevealed) {
    if (!Vanilla::checkBoard(currentMines, totalMines, remainingUnrevealed) || totalMines % size)
        return false;
    int target = totalMines / size;
    for (int index = 0; index < size; ++index) {
        int rowMines = 0, rowUnknown = 0, colMines = 0, colUnknown = 0;
        for (int other = 0; other < size; ++other) {
            rowMines += grid[index][other] == -2;
            rowUnknown += grid[index][other] == -1;
            colMines += grid[other][index] == -2;
            colUnknown += grid[other][index] == -1;
        }
        if (rowMines > target || rowMines + rowUnknown < target ||
            colMines > target || colMines + colUnknown < target)
            return false;
    }
    return true;
}

} // namespace Balance
#endif
