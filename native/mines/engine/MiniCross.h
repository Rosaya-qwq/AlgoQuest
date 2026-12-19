#pragma once
#include "Cross.h"

namespace MiniCross {
inline constexpr int ruleId = 18;
inline auto neighbors(int r, int c, int size) {
    return Cross::neighbors(r, c, size, 1);
}
}
