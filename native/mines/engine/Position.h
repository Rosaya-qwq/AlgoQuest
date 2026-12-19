#pragma once
#include "Solver.h"
#include "Record.h"
#include <map>
#include <stdexcept>

namespace MineVar {
// A prime on # changes the set of annotations. It is independent of
// the prime on a field, for example [D'][#'] selects &'D'.
inline GraphicModeInfo modeFromLabel(const std::string& label) {
    GraphicModeInfo mode;
    std::string error;
    if (label.starts_with('+')) {
        if (configureCombinedRule(label.substr(1),mode,error)) return mode;
    } else if (label.starts_with('&')) {
        bool extended = label.starts_with("&'");
        if (configureHashtagCombined(label.substr(extended ? 2 : 1),mode,error)) {
            mode.extendedAnnotations = extended;
            return mode;
        }
    } else if (label == "#" || label == "#'") {
        getGraphicModeInfo('#',mode);
        mode.extendedAnnotations = label == "#'";
        return mode;
    } else if (getGraphicModeInfo(label,mode)) {
        return mode;
    }
    throw std::runtime_error("unsupported rule " + label + (error.empty() ? "" : ": " + error));
}

// Each annotated cell describes its own combination of range, counting rule and offset.
inline GraphicModeInfo annotatedRule(char token) {
    static const std::map<char, std::string> labels{
        {'O',"V"}, {'M',"M"}, {'N',"N"}, {'G',"L"}, {'L',"L"}, {'T',"W"}, {'S',"P"},
        {'Z',"X"}, {'I',"E"}, {'X',"K"}, {'Y',"X'"}, {'R',"W'"}, {'H',"E'"},
        {'A',"+MN"}, {'B',"+MX"}, {'C',"+NX"}, {'D',"+LM"}, {'E',"+LM"}
    };
    return modeFromLabel(labels.at(token));
}

inline std::string bankTokens(const GraphicModeInfo& mode, const std::string& label) {
    if (mode.perClueRules)
        return mode.extendedAnnotations ? "OMNGLTSZIXYRHABCDE" : "OMNGLTSZI";
    if (mode.additionalClueRuleId >= 0) {
        auto has = [&](char ch) { return label.contains(ch); };
        if (has('L')) return "GL";
        if (has('N')) return "N";
        if (has('M')) return "M";
        throw std::runtime_error("unknown bank clue combination: " + label);
    }
    static const std::map<std::string,std::string> tokens{
        {"V","O"},{"M","M"},{"N","N"},{"W","T"},{"P","S"},{"X","Z"},
        {"E","I"},{"K","X"},{"L","GL"},{"X'","Y"},{"E'","H"},{"W'","R"}
    };
    return isFieldRule(mode.ruleId) ? "O" : tokens.at(getRuleLabel(mode.ruleId));
}

inline void validateRecord(const Record& rec, const GraphicModeInfo& mode) {
    if (rec.rows != rec.cols || rec.cells.size() != size_t(rec.rows * rec.cols) ||
        std::count(rec.cells.begin(), rec.cells.end(), 'f') != rec.mines)
        throw std::runtime_error(rec.name + ": invalid board or mine count");
    const auto alphabet = "Q" + bankTokens(mode, rec.rule);
    for (unsigned char ch : rec.cells)
        if (ch != 'f' && !alphabet.contains(static_cast<char>(std::toupper(ch))))
            throw std::runtime_error(rec.name + ": unexpected token " + static_cast<char>(ch));
}

// Decode only the clue being shown. The exact solver receives no unopened answer tokens.
inline void reveal(const Record& rec, int i, const GraphicModeInfo& mode, MinesweeperBoard& board) {
    const int n = rec.cols, r = i / n, c = i % n;
    const char token = static_cast<char>(std::toupper(static_cast<unsigned char>(rec.cells[i])));
    auto inside = [n](int y, int x) { return y >= 0 && x >= 0 && y < n && x < n; };
    auto mine = [&](int y, int x) { return inside(y,x) && rec.cells[y*n+x] == 'f'; };
    if (token == 'F') throw std::runtime_error(rec.name + ": opened cell conflicts with bank");
    if (token == 'Q') { board.setCell(r,c,SAFE_UNKNOWN); board.setGiven(r,c,true); return; }
    const auto& clueMode = mode.perClueRules ? annotatedRule(token) : mode;
    const int rule = clueMode.ruleId;
    const auto uses = [&](int id) { return id == rule || id == clueMode.additionalClueRuleId; };
    static constexpr int ring[][2] = {{-1,-1},{-1,0},{-1,1},{0,1},{1,1},{1,0},{1,-1},{0,-1}};
    int total = 0, colored = 0;
    bool occupied[8]{};
    auto count = [&](int y, int x) {
        if (mine(y,x)) {
            ++total;
            colored += (y+x) % 2;
        }
    };
    if (uses(10) || uses(MiniCross::ruleId)) {
        int radius = uses(10) ? 2 : 1;
        for (int d = 1; d <= radius; ++d) {
            count(r+d,c); count(r-d,c); count(r,c+d); count(r,c-d);
        }
    } else if (uses(Knight::ruleId)) {
        for (int dy : {-2,-1,1,2}) {
            int dx = 3 - std::abs(dy);
            count(r+dy,c+dx); count(r+dy,c-dx);
        }
    } else {
        for (int j = 0; j < 8; ++j) {
            int y = r + ring[j][0], x = c + ring[j][1];
            occupied[j] = mine(y,x);
            count(y,x);
        }
    }
    int coloredValue = colored * (uses(2) ? 2 : 1);
    int uncolored = total - colored;
    int clue = uses(8) ? std::abs(uncolored - coloredValue) : uncolored + coloredValue;
    std::string text;
    if (uses(4)) {
        clue = token == 'G' || token == 'D' ? clue + 1 : std::abs(clue - 1);
    } else if (uses(14) || uses(SightDifference::ruleId)) {
        int vertical = 0, horizontal = 0;
        for (int j : {1,3,5,7}) {
            int y = r + ring[j][0], x = c + ring[j][1];
            while (inside(y,x) && !mine(y,x)) {
                if (y == r) ++horizontal;
                else ++vertical;
                y += ring[j][0]; x += ring[j][1];
            }
        }
        if (uses(14)) clue = 1 + horizontal + vertical;
        else {
            clue = std::abs(vertical - horizontal);
            if (clue) text = (vertical > horizontal ? "V" : "H") + std::to_string(clue);
        }
    } else if (uses(6) || uses(12) || uses(LongestWall::ruleId)) {
        std::vector<int> groups;
        if (total == 8) groups.push_back(8);
        else for (int j = 0; j < 8; ++j) {
            if (!occupied[j] || occupied[(j+7)%8]) continue;
            int length = 1;
            while (occupied[(j+length)%8]) ++length;
            groups.push_back(length);
        }
        std::ranges::sort(groups);
        if (uses(12)) clue = static_cast<int>(groups.size());
        else if (uses(LongestWall::ruleId)) clue = groups.empty() ? 0 : groups.back();
        else text = Wall::formatGroups(groups);
    }
    board.setCell(r,c,clue);
    board.setRule(r,c,rule);
    board.setAdditionalClueRule(r,c,clueMode.additionalClueRuleId);
    board.setClueText(r,c,text.empty() ? std::to_string(clue) : text);
    board.setGiven(r,c,true);
}

inline MinesweeperBoard makeBoard(const Record& rec, const GraphicModeInfo& mode, bool layouts = false) {
    validateRecord(rec, mode);
    int n = rec.cols;
    MinesweeperBoard board(n, rec.mines, mode.fieldRuleId >= 0 ? mode.fieldRuleId : mode.ruleId,
                           mode.ruleId, mode.perClueRules, mode.additionalFieldRuleIds, mode.additionalClueRuleId);
    for (int i = 0; i < n*n; ++i) {
        char ch = rec.cells[i];
        if (layouts && ch == 'f') board.setCell(i/n,i%n,MINE);
        else if (layouts || std::isupper(static_cast<unsigned char>(ch))) reveal(rec,i,mode,board);
    }
    return board;
}
}
