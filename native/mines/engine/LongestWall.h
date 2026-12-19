#pragma once
#include "Wall.h"

namespace LongestWall {
inline constexpr int ruleId = 19;
inline int clueValue(const std::vector<std::pair<int, int>>& cells, int mask) {
    const auto lengths = Wall::getGroupsFromPattern(cells, mask);
    return lengths.empty() ? 0 : lengths.back();
}
}
