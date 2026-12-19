#pragma once
#include <string>

namespace MineVar {
struct Record {
    std::string name, rule, cells;
    int rows, cols, mines, id;
};
}
