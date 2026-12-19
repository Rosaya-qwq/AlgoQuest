#pragma once
#include "Position.h"
#include <numeric>

namespace MineVar {
inline constexpr auto featureNames = std::to_array<const char*>({
    "bias", "density", "edge_distance", "border", "corner", "colored", "row_unknown", "col_unknown",
    "horizontal_unknown", "vertical_unknown", "diagonal_unknown", "knight_unknown", "tight_quad",
    "clue_count", "support_sum", "support_low", "support_high", "local_safe", "local_mine",
    "sight_distance", "sight_length", "sight_near", "sight_axis", "weighted_support"
});
using RuleWeights = std::array<double, featureNames.size()>;
inline constexpr auto policyKind = "minevar-rule-logistic-v1";

struct LocalSupport {
    int count = 0;
    double sum = 0, low = 0, high = 0, distance = 0, length = 0, proximity = 0, axis = 0;
};

// This function takes only the visible position, including already proven mines.
// The exact same code runs at training, evaluation and game time.
template<class Visitor>
void forEachFeature(const MinesweeperBoard& board, ContradictionSolver& solver, Visitor visit) {
    int n = board.getSize(), left = board.getTotalMines(), unknown = 0;
    std::array<int, 8> rows{}, cols{};
    std::array<LocalSupport, 64> support{};
    for (int r = 0; r < n; ++r) for (int c = 0; c < n; ++c) {
        int state = board.getCell(r,c);
        if (state == MINE) --left;
        if (state == UNREVEALED) { ++unknown; ++rows[r]; ++cols[c]; }
    }
    if (!unknown) return;
    double density = double(left) / unknown;
    solver.visitCandidateSupport([&](int r, int c, int y, int x, int clue, bool sight, int mine, int safe) {
        if (!mine && !safe) return; // the solver will reject the inconsistent clue
        auto& s = support[r*n+c];
        double margin = double(mine-safe) / (mine+safe);
        ++s.count;
        s.sum += margin;
        s.low = std::min(s.low, margin);
        s.high = std::max(s.high, margin);
        if (sight) {
            int d = std::abs(y-r) + std::abs(x-c);
            s.distance += double(d) / n;
            s.length += double(std::abs(clue)) / (2*n-1);
            s.proximity += 1. / d;
            s.axis += double(y == r ? -clue : clue) / (d*n);
        }
    });
    auto hidden = [&](int r, int c) {
        return r >= 0 && c >= 0 && r < n && c < n && board.getCell(r,c) == UNREVEALED;
    };
    for (int r = 0; r < n; ++r) for (int c = 0; c < n; ++c) {
        if (!hidden(r,c)) continue;
        int dr = std::min(r,n-1-r), dc = std::min(c,n-1-c);
        int h = hidden(r,c-1) + hidden(r,c+1), v = hidden(r-1,c) + hidden(r+1,c);
        int diag = 0, knight = 0, tight = 4;
        for (int y : {-1,1}) for (int x : {-1,1}) {
            diag += hidden(r+y,c+x);
            knight += hidden(r+2*y,c+x) + hidden(r+y,c+2*x);
            if (r+y < 0 || r+y >= n || c+x < 0 || c+x >= n) continue;
            if (board.getCell(r+y,c) != MINE && board.getCell(r,c+x) != MINE && board.getCell(r+y,c+x) != MINE)
                tight = std::min(tight, 1 + hidden(r+y,c) + hidden(r,c+x) + hidden(r+y,c+x));
        }
        auto& s = support[r*n+c];
        double colored = (r+c)%2;
        RuleWeights f{1., density, std::min(dr,dc)/3., double(!dr || !dc), double(!dr && !dc),
                      colored, double(rows[r])/n, double(cols[c])/n, h/2., v/2., diag/4., knight/8.,
                      (4-tight)/3., s.count/4., s.sum, s.low, s.high, double(s.low == -1), double(s.high == 1),
                      s.distance, s.length, s.proximity, s.axis, colored*s.sum};
        visit(r*n+c, f);
    }
}

inline double logit(const RuleWeights& w, const RuleWeights& f) {
    return std::inner_product(w.begin(), w.end(), f.begin(), 0.);
}

} // namespace MineVar
