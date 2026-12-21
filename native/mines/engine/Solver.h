#pragma once
#include "AntiKnight.h"
#include "Battleship.h"
#include "LongestWall.h"
#include "MiniCross.h"
#include "RequiredTriplet.h"
#include "SightDifference.h"
#include "Unary.h"
#include "Balance.h"
#include "Horizontal.h"
#include "Connected.h"
#include "Cross.h"
#include "Dual.h"
#include "Eyesight.h"
#include <array>
#include <bit>
#include <cstdint>
#include <optional>
#include <string_view>
#include <utility>
#include "Liar.h"
#include "Multiple.h"
#include "Negation.h"
#include "Outside.h"
#include "Partition.h"
#include "Quad.h"
#include "Snake.h"
#include "Triplet.h"
#include "Vanilla.h"
#include "Wall.h"
#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <sstream>
#include <string>
#include <vector>

using namespace std;

// === State Constants ===
const int UNREVEALED = -1;
const int MINE = -2;
const int SAFE_UNKNOWN = -3;

inline void clearScreen() {
#ifdef _WIN32
    system("cls");
#else
    system("clear");
#endif
}

inline void moveCursorTo(int row, int col) {
    cout << "\033[" << row << ";" << col << "H";
}

// === Hex Clue Helpers ===
inline int parseHexClue(char c) {
    if (c >= '0' && c <= '9')
        return c - '0';
    if (c >= 'A' && c <= 'F')
        return c - 'A' + 10;
    if (c >= 'a' && c <= 'f')
        return c - 'a' + 10;
    return -1;
}

inline char formatHexClue(int clue) {
    if (clue >= 0 && clue <= 9)
        return '0' + clue;
    if (clue >= 10 && clue <= 15)
        return 'A' + (clue - 10);
    return '?';
}

inline void hideCursor() {
    cout << "\033[?25l" << flush;
}

inline void showCursor() {
    cout << "\033[?25h" << flush;
}

struct CursorVisibilityGuard {
    CursorVisibilityGuard() { hideCursor(); }
    ~CursorVisibilityGuard() { showCursor(); }
};

inline bool parseNumericClue(const string& clueText, int& clue) {
    if (clueText.empty())
        return false;

    bool isDecimal = all_of(clueText.begin(), clueText.end(), [](unsigned char ch) { return isdigit(ch); });
    if (isDecimal) {
        try {
            int value = stoi(clueText);
            if (value >= 0 && value <= 15) {
                clue = value;
                return true;
            }
        } catch (...) {
            return false;
        }
    }

    if (clueText.size() == 1) {
        int value = parseHexClue(clueText[0]);
        if (value >= 0 && value <= 15) {
            clue = value;
            return true;
        }
    }

    return false;
}

inline bool parseOneBasedIndex(const string& text, int& index) {
    if (text.empty())
        return false;
    if (!all_of(text.begin(), text.end(), [](unsigned char ch) { return isdigit(ch); }))
        return false;

    try {
        int value = stoi(text);
        if (value <= 0)
            return false;
        index = value - 1;
        return true;
    } catch (...) {
        return false;
    }
}

inline bool parseColumnToken(const string& text, int& col) {
    if (text.size() == 1 && isalpha((unsigned char)text[0])) {
        col = toupper((unsigned char)text[0]) - 'A';
        return true;
    }

    return false;
}

// === Rule Display Helper ===
inline char getRuleChar(int ruleId) {
    switch (ruleId) {
    case Knight::ruleId: return 'K';
    case AntiKnight::ruleId: return 'A';
    case Horizontal::ruleId: return 'H';
    case Unary::ruleId: return 'U';
    case MiniCross::ruleId: return 'X';
    case LongestWall::ruleId: return 'W';
    case SightDifference::ruleId: return 'E';
    case Battleship::ruleId: return 'D';
    case RequiredTriplet::ruleId: return 'T';
    case -1:
        return '+';
    case -2:
        return '#';
    case -3:
        return '&';
    case 0:
        return 'V';
    case 1:
        return 'Q';
    case 2:
        return 'M';
    case 3:
        return 'C';
    case 4:
        return 'L';
    case 5:
        return 'T';
    case 6:
        return 'W';
    case 7:
        return 'O';
    case 8:
        return 'N';
    case 9:
        return 'D';
    case 10:
        return 'X';
    case 11:
        return 'S';
    case 12:
        return 'P';
    case 13:
        return 'B';
    case 14:
        return 'E';
    default:
        return '?';
    }
}

inline string getRuleLabel(int id) {
    string label(1, getRuleChar(id));
    if (id == MiniCross::ruleId || id == LongestWall::ruleId || id == SightDifference::ruleId ||
        id == Battleship::ruleId || id == RequiredTriplet::ruleId)
        label += '\'';
    return label;
}

inline int getHashtagClueRule(char symbol) {
    switch (toupper((unsigned char)symbol)) {
    case 'V': return 0;
    case 'M': return 2;
    case 'L': return 4;
    case 'W': return 6;
    case 'N': return 8;
    case 'X': return 10;
    case 'P': return 12;
    case 'E': return 14;
    case 'K': return Knight::ruleId;
    default: return -999;
    }
}

class MinesweeperBoard {
  private:
    int size;
    int totalMines;
    int boardRule;
    vector<int> additionalBoardRules;
    int defaultClueRule;
    int additionalClueRule;
    bool annotatedClues;
    vector<vector<int>> grid;
    vector<vector<bool>> isGiven;
    vector<vector<int>> ruleGrid;
    vector<vector<int>> extraClueGrid;
    vector<vector<string>> clueTextGrid;

    void printHorizontalLine() const {
        cout << "   +";
        for (int j = 0; j < size; ++j)
            cout << "---+";
        cout << "\033[K\n";
    }

    int getMessageStartRow() const { return size * 2 + 7; }

  public:
    MinesweeperBoard(int s, int mines, int bRule, int cRule = -999, bool annotated = false,
                     vector<int> extraRules = {}, int extraClue = -999)
        : size(s), totalMines(mines), boardRule(bRule),
          additionalBoardRules(std::move(extraRules)),
          defaultClueRule(cRule == -999 ? bRule : cRule),
          additionalClueRule(extraClue),
          annotatedClues(annotated || bRule == -2) {
        grid.resize(size, vector<int>(size, UNREVEALED));
        isGiven.resize(size, vector<bool>(size, false));
        ruleGrid.resize(size, vector<int>(size, -999));
        extraClueGrid.resize(size, vector<int>(size, extraClue));
        clueTextGrid.resize(size, vector<string>(size));
    }

    void printBoard(const vector<vector<int>>* deducedGrid = nullptr) const {
        moveCursorTo(1, 1);
        string header = "=== Current Board (" + to_string(size) + "x" + to_string(size) +
                        ", Remaining Mines: " + to_string(totalMines) + ") ===";
        string separator(header.size(), '=');

        cout << header << "\033[K\n\n";

        cout << "     ";
        for (int j = 0; j < size; ++j)
            cout << (char)('A' + j) << "   ";
        cout << "\033[K\n";

        printHorizontalLine();

        for (int i = 0; i < size; ++i) {
            cout << " " << (i + 1) << " |";
            for (int j = 0; j < size; ++j) {
                cout << " ";

                int cellState = grid[i][j];
                bool isDeduced = (deducedGrid && (*deducedGrid)[i][j] != UNREVEALED);

                if (isDeduced)
                    cellState = (*deducedGrid)[i][j];

                bool highlightGreen = isGiven[i][j];

                if (cellState == MINE) {
                    cout << "\033[1;31m*\033[0m";
                } else {
                    if (highlightGreen)
                        cout << "\033[1;32m";
                    else if (isDeduced)
                        cout << "\033[1;33m";

                    if (cellState == UNREVEALED)
                        cout << " ";
                    else if (cellState == SAFE_UNKNOWN)
                        cout << "?";
                    else if (cellState >= 0 && cellState <= 15) {
                        cout << getRuleChar(ruleGrid[i][j]);
                    } else
                        cout << cellState;

                    if (highlightGreen || isDeduced)
                        cout << "\033[0m";
                }

                cout << " |";
            }
            cout << "\033[K\n";
            printHorizontalLine();
        }
        cout << "\n" << separator << "\033[K\n";
        cout << "\033[J";
    }

    void clearMessageArea() const {
        moveCursorTo(getMessageStartRow(), 1);
        cout << "\033[J";
    }

    int getSize() const { return size; }
    int getTotalMines() const { return totalMines; }
    // Keep each revealed clue's own rules, but do not use field constraints
    // (e.g. T forbidding a three-mine line) to reduce its local patterns.
    MinesweeperBoard cluesOnly() const {
        auto copy = *this;
        copy.boardRule = 0;
        copy.additionalBoardRules.clear();
        return copy;
    }

    int getBoardRule() const { return boardRule; }
    const vector<int>& getAdditionalBoardRules() const { return additionalBoardRules; }
    int getDefaultClueRule() const { return defaultClueRule; }
    int getAdditionalClueRule() const { return additionalClueRule; }
    int getAdditionalClueRule(int r, int c) const { return extraClueGrid[r][c]; }
    void setAdditionalClueRule(int r, int c, int rule) { extraClueGrid[r][c] = rule; }
    bool hasAnnotatedClues() const { return annotatedClues; }
    int getCell(int r, int c) const { return grid[r][c]; }
    int getRule(int r, int c) const { return ruleGrid[r][c]; }
    const string& getClueText(int r, int c) const { return clueTextGrid[r][c]; }
    bool getIsGiven(int r, int c) const { return isGiven[r][c]; }
    const vector<vector<int>>& getGrid() const { return grid; }

    void setCell(int r, int c, int state) { grid[r][c] = state; }
    void setRule(int r, int c, int rule) { ruleGrid[r][c] = rule; }
    void setClueText(int r, int c, const string& clueText) { clueTextGrid[r][c] = clueText; }
    void setGiven(int r, int c, bool val) { isGiven[r][c] = val; }
};

// === Solver Engine ===
struct SearchCell {
    int r, c, weight;
};

struct ForcedMoveAnalysis {
    bool consistent = false;
    vector<pair<int, int>> mines;
    vector<pair<int, int>> safeCells;
};

struct HistoryMove {
    int r, c;
    int prevState;
    int prevRule;
    string prevClueText;
    bool prevGiven;
    int newState;
    int newRule;
    string newClueText;
    bool newGiven;
};

struct CluePatternCache {
    int r, c;
    int clue;
    int ruleId;
    int additionalRuleId = -999;
    int maxValue;
    vector<int> wallGroups;
    vector<pair<int, int>> neighbors;
    vector<int> weights;
    vector<int> legalMasks;
    bool usesSight() const {
        return ruleId == 14 || additionalRuleId == 14 || ruleId == SightDifference::ruleId;
    }
};

class ContradictionSolver {
  private:
    MinesweeperBoard& board;
    vector<CluePatternCache> clueCaches;
    vector<vector<vector<int>>> clueIndicesByCell;
    vector<vector<int>> clueIndexAtCell;
    vector<HistoryMove> history;
    vector<vector<vector<int>>> solutionWitnesses;
    bool retainWitness = true;
    unsigned long long searchNodes = 0;

    void rememberSolution() {
        if (retainWitness && solutionWitnesses.size() < 256)
            solutionWitnesses.push_back(board.getGrid());
    }

    bool hasCompatibleWitness() const {
        const auto& grid = board.getGrid();
        for (const auto& witness : solutionWitnesses) {
            bool compatible = true;
            for (int r = 0; compatible && r < board.getSize(); ++r) {
                for (int c = 0; c < board.getSize(); ++c) {
                    if (grid[r][c] == UNREVEALED)
                        continue;
                    if ((grid[r][c] == MINE) != (witness[r][c] == MINE)) {
                        compatible = false;
                        break;
                    }
                }
            }
            if (compatible)
                return true;
        }
        return false;
    }

    bool isImplementedClueRule(int ruleId) const {
        return (ruleId >= 0 && ruleId <= 14) || ruleId == Knight::ruleId ||
               ruleId == AntiKnight::ruleId || ruleId == Horizontal::ruleId ||
               ruleId == Unary::ruleId || ruleId == Battleship::ruleId || ruleId == RequiredTriplet::ruleId ||
               ruleId == MiniCross::ruleId || ruleId == LongestWall::ruleId || ruleId == SightDifference::ruleId;
    }

    bool hasBoardRule(int ruleId) const {
        const auto& extra = board.getAdditionalBoardRules();
        return board.getBoardRule() == ruleId || find(extra.begin(), extra.end(), ruleId) != extra.end();
    }

    int getRuleMineWeight(int ruleId, int r, int c) const { return (ruleId == 2) ? Multiple::getMineWeight(r, c) : 1; }

    bool isLegalClueValue(int ruleId, int clue, int value) const {
        if (ruleId == 4) {
            return Liar::isLegalValue(clue, value);
        }
        return value == clue;
    }

    void refreshClueCaches() {
        int size = board.getSize();
        const auto& grid = board.getGrid();

        clueCaches.clear();
        clueIndicesByCell.assign(size, vector<vector<int>>(size));
        clueIndexAtCell.assign(size, vector<int>(size, -1));

        for (int i = 0; i < size; ++i) {
            for (int j = 0; j < size; ++j) {
                if (grid[i][j] < 0 || grid[i][j] > 15)
                    continue;
                if (!isImplementedClueRule(board.getRule(i, j)))
                    continue;

                CluePatternCache cache;
                cache.r = i;
                cache.c = j;
                cache.clue = grid[i][j];
                cache.ruleId = board.getRule(i, j);
                cache.additionalRuleId = board.getAdditionalClueRule(i, j);
                cache.maxValue = 0;
                if (cache.ruleId == 6) {
                    int wallTotalMines = 0;
                    if (!Wall::parseClue(board.getClueText(i, j), cache.wallGroups, wallTotalMines))
                        continue;
                }

                bool crossScope = cache.ruleId == 10 || cache.additionalRuleId == 10;
                bool eyesightScope = cache.usesSight();
                if (cache.ruleId == SightDifference::ruleId &&
                    !SightDifference::parse(board.getClueText(i, j), cache.clue))
                    cache.clue = size; // Invalid direction must make the clue impossible.
                bool weighted = cache.ruleId == 2 || cache.additionalRuleId == 2;
                bool liar = cache.ruleId == 4 || cache.additionalRuleId == 4;
                bool negation = cache.ruleId == 8 || cache.additionalRuleId == 8;
                bool partition = cache.ruleId == 12 || cache.additionalRuleId == 12;
                if (cache.ruleId == Knight::ruleId)
                    cache.neighbors = Knight::neighbors(i, j, size);
                else if (cache.ruleId == MiniCross::ruleId)
                    cache.neighbors = MiniCross::neighbors(i, j, size);
                else if (crossScope)
                    cache.neighbors = Cross::neighbors(i, j, size);
                else if (eyesightScope)
                    cache.neighbors = Eyesight::rayCells(i, j, size);
                else {
                    for (int dx = -1; dx <= 1; ++dx) {
                        for (int dy = -1; dy <= 1; ++dy) {
                            if (dx == 0 && dy == 0)
                                continue;
                            int nx = i + dx;
                            int ny = j + dy;
                            if (nx >= 0 && nx < size && ny >= 0 && ny < size)
                                cache.neighbors.push_back({nx, ny});
                        }
                    }
                }
                for (const auto& neighbor : cache.neighbors) {
                    int weight = weighted ? Multiple::getMineWeight(neighbor.first, neighbor.second) : 1;
                    cache.weights.push_back(weight);
                    cache.maxValue += weight;
                }

                int neighborCount = (int)cache.neighbors.size();
                int stateCount = eyesightScope ? 0 : 1 << neighborCount;
                for (int mask = 0; mask < stateCount; ++mask) {
                    int value = 0;
                    for (int bit = 0; bit < neighborCount; ++bit) {
                        if (mask & (1 << bit))
                            value += cache.weights[bit];
                    }

                    bool matchesClue = false;
                    if (cache.ruleId == 6)
                        matchesClue = value == cache.clue &&
                                      Wall::matchesPattern(cache.wallGroups, cache.neighbors, mask);
                    else if (cache.ruleId == LongestWall::ruleId)
                        matchesClue = LongestWall::clueValue(cache.neighbors, mask) == cache.clue;
                    else {
                        if (negation) {
                            int colored = 0, uncolored = 0;
                            for (int bit = 0; bit < neighborCount; ++bit) {
                                if (!(mask & (1 << bit)))
                                    continue;
                                if ((cache.neighbors[bit].first + cache.neighbors[bit].second) % 2)
                                    colored += cache.weights[bit];
                                else
                                    uncolored += cache.weights[bit];
                            }
                            value = abs(colored - uncolored);
                        } else if (partition) {
                            value = Partition::clueValue(i, j, size, cache.neighbors, mask);
                        }
                        matchesClue = liar ? Liar::isLegalValue(cache.clue, value) : value == cache.clue;
                    }
                    if (matchesClue &&
                        (!hasBoardRule(5) || Triplet::isLegalPattern(size, grid, cache.neighbors, mask))) {
                        cache.legalMasks.push_back(mask);
                    }
                }

                int clueIndex = (int)clueCaches.size();
                clueCaches.push_back(cache);
                clueIndexAtCell[i][j] = clueIndex;

                for (const auto& cell : clueCaches.back().neighbors) {
                    clueIndicesByCell[cell.first][cell.second].push_back(clueIndex);
                }
            }
        }
    }

    void buildCompatibilityMasks(const CluePatternCache& cache, int& requiredMineMask, int& requiredSafeMask,
                                 int forcedR = -1, int forcedC = -1, int forcedState = UNREVEALED) const {
        requiredMineMask = 0;
        requiredSafeMask = 0;
        const auto& grid = board.getGrid();

        for (int bit = 0; bit < (int)cache.neighbors.size(); ++bit) {
            int r = cache.neighbors[bit].first;
            int c = cache.neighbors[bit].second;
            int state = grid[r][c];

            if (r == forcedR && c == forcedC)
                state = forcedState;

            if (state == MINE) {
                requiredMineMask |= (1 << bit);
            } else if (state != UNREVEALED) {
                requiredSafeMask |= (1 << bit);
            }
        }
    }

    int countCompatiblePatterns(const CluePatternCache& cache, int forcedR = -1, int forcedC = -1,
                                int forcedState = UNREVEALED) const {
        if (cache.ruleId == SightDifference::ruleId)
            return SightDifference::possibleClue(cache.r, cache.c, board.getSize(), board.getGrid(),
                                                cache.clue, forcedR, forcedC, forcedState);
        if (cache.usesSight()) {
            auto possible = [&](int value) {
                return Eyesight::possibleClue(cache.r, cache.c, board.getSize(), board.getGrid(), value,
                                              forcedR, forcedC, forcedState);
            };
            if (cache.ruleId == 4 || cache.additionalRuleId == 4)
                return possible(cache.clue - 1) || possible(cache.clue + 1) ? 1 : 0;
            return possible(cache.clue) ? 1 : 0;
        }
        int requiredMineMask = 0;
        int requiredSafeMask = 0;
        buildCompatibilityMasks(cache, requiredMineMask, requiredSafeMask, forcedR, forcedC, forcedState);

        int count = 0;
        for (int mask : cache.legalMasks) {
            if ((mask & requiredMineMask) == requiredMineMask && (mask & requiredSafeMask) == 0) {
                if (hasBoardRule(5) &&
                    !Triplet::isLegalPattern(board.getSize(), board.getGrid(), cache.neighbors, mask)) {
                    continue;
                }
                ++count;
            }
        }
        return count;
    }

    bool allCluesStillPossible() const {
        for (const auto& cache : clueCaches) {
            if (countCompatiblePatterns(cache) == 0)
                return false;
        }
        return true;
    }

    pair<int, int> safeNextToCompletedClue(const vector<double>& risk) const {
        pair<int, int> best = {-1, -1};
        auto prefer = [&](auto a, auto b) {
            return b.first < 0 || (!risk.empty() && risk[a.first * board.getSize() + a.second] <
                                                  risk[b.first * board.getSize() + b.second]);
        };
        for (const auto& cache : clueCaches) {
            pair<int, int> firstUnknown = {-1, -1};
            bool allUnknownsSafe = true;
            for (const auto& cell : cache.neighbors) {
                if (board.getCell(cell.first, cell.second) != UNREVEALED)
                    continue;
                if (prefer(cell, firstUnknown))
                    firstUnknown = cell;
                if (countCompatiblePatterns(cache, cell.first, cell.second, MINE) != 0) {
                    allUnknownsSafe = false;
                    break;
                }
            }
            if (allUnknownsSafe && firstUnknown.first >= 0 && prefer(firstUnknown, best)) {
                best = firstUnknown;
                if (risk.empty()) break;
            }
        }
        return best;
    }

    int calculateWeight(int r, int c) {
        int size = board.getSize();
        int edgeDist = min({r, size - 1 - r, c, size - 1 - c});
        int weight = edgeDist;

        bool hasDualRule = board.getBoardRule() == 9 ||
                           find(board.getAdditionalBoardRules().begin(),
                                board.getAdditionalBoardRules().end(), 9) !=
                               board.getAdditionalBoardRules().end();
        if (hasDualRule) {
            // A Dual clue constrains its eight neighbors, while a domino
            // partner can lie one more square away. Search that 5x5 halo
            // before unrelated unknown cells.
            for (const auto& cache : clueCaches) {
                int distance = max(abs(cache.r - r), abs(cache.c - c));
                if (distance == 2)
                    weight += 500;
            }
            static const int dirs[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
            for (const auto& dir : dirs) {
                int nr = r + dir[0], nc = c + dir[1];
                if (nr >= 0 && nr < size && nc >= 0 && nc < size && board.getCell(nr, nc) == MINE)
                    weight += 1500;
            }
        }

        if (hasBoardRule(5)) {
            // A forbidden three-in-a-row can involve a clue neighbor and a
            // cell two steps farther away, so keep that halo near the front.
            for (const auto& cache : clueCaches) {
                int distance = max(abs(cache.r - r), abs(cache.c - c));
                if (distance == 2)
                    weight += 650;
            }
        }

        if (hasBoardRule(3)) {
            int adjacentMines = 0;
            for (int dr = -1; dr <= 1; ++dr)
                for (int dc = -1; dc <= 1; ++dc) {
                    int nr = r + dr, nc = c + dc;
                    if ((dr || dc) && nr >= 0 && nr < size && nc >= 0 && nc < size)
                        adjacentMines += board.getCell(nr, nc) == MINE;
                }
            weight += adjacentMines * 1300;
        }

        bool hasQuadRule = board.getBoardRule() == 1 ||
                           find(board.getAdditionalBoardRules().begin(),
                                board.getAdditionalBoardRules().end(), 1) !=
                               board.getAdditionalBoardRules().end();
        if (hasQuadRule) {
            for (int top = max(0, r - 1); top <= min(r, size - 2); ++top) {
                for (int left = max(0, c - 1); left <= min(c, size - 2); ++left) {
                    bool hasMine = false;
                    int unknowns = 0;
                    for (int dr = 0; dr <= 1; ++dr)
                        for (int dc = 0; dc <= 1; ++dc) {
                            int state = board.getCell(top + dr, left + dc);
                            hasMine |= state == MINE;
                            unknowns += state == UNREVEALED;
                        }
                    if (!hasMine)
                        weight += unknowns == 1 ? 20000 : (unknowns == 2 ? 1200 : 80);
                }
            }
        }

        if (r < 0 || r >= (int)clueIndicesByCell.size() || c < 0 || c >= (int)clueIndicesByCell[r].size()) {
            return weight;
        }

        for (int clueIndex : clueIndicesByCell[r][c]) {
            const CluePatternCache& cache = clueCaches[clueIndex];
            if (cache.usesSight()) {
                int minePossible = countCompatiblePatterns(cache, r, c, MINE);
                int safePossible = countCompatiblePatterns(cache, r, c, SAFE_UNKNOWN);
                weight += 400 + (minePossible == 0 || safePossible == 0 ? 20000 : 0);
                continue;
            }
            int totalStates = 1 << (int)cache.neighbors.size();
            int legalStates = (int)cache.legalMasks.size();
            int compatibleStates = countCompatiblePatterns(cache);
            int mineStates = countCompatiblePatterns(cache, r, c, MINE);
            int safeStates = countCompatiblePatterns(cache, r, c, SAFE_UNKNOWN);

            if (compatibleStates == 0)
                return numeric_limits<int>::max() / 4;

            int distanceFromMiddle = abs(cache.maxValue - cache.clue * 2);
            int valuePressure = (totalStates * 100) / max(1, legalStates);
            int cluePressure = distanceFromMiddle * 50;
            int currentPressure = (legalStates * 400) / max(1, compatibleStates);
            int branchPressure = (mineStates == 0 || safeStates == 0) ? 20000 : 0;
            branchPressure += (compatibleStates - min(mineStates, safeStates)) * 20;

            weight += valuePressure + cluePressure + currentPressure + branchPressure;
        }

        return weight;
    }

    bool isValidGrid(const vector<vector<int>>& grid, int currentMines, int remainingUnrevealed) {
        if (!Vanilla::checkBoard(currentMines, board.getTotalMines(), remainingUnrevealed))
            return false;
        auto checkRule = [&](int ruleId) {
            if (ruleId == Battleship::ruleId)
                return Battleship::checkBoard(board.getSize(), grid, board.getTotalMines());
            if (ruleId == RequiredTriplet::ruleId)
                return RequiredTriplet::checkBoard(board.getSize(), grid, board.getTotalMines() - currentMines);
            if (ruleId == Unary::ruleId)
                return Unary::checkBoard(board.getSize(), grid);
            if (ruleId == AntiKnight::ruleId)
                return AntiKnight::checkBoard(board.getSize(), grid, board.getTotalMines());
            if (ruleId == Horizontal::ruleId)
                return Horizontal::checkBoard(board.getSize(), grid, board.getTotalMines());
            if (ruleId == 1) {
                return Quad::checkBoard(board.getSize(), grid, currentMines, board.getTotalMines(),
                                        remainingUnrevealed);
            } else if (ruleId == 3) {
                return Connected::checkBoard(board.getSize(), grid, currentMines, board.getTotalMines(),
                                             remainingUnrevealed);
            } else if (ruleId == 5) {
                return Triplet::checkBoard(board.getSize(), grid, currentMines, board.getTotalMines(),
                                           remainingUnrevealed);
            } else if (ruleId == 7) {
                return Outside::checkBoard(board.getSize(), grid, currentMines, board.getTotalMines(),
                                           remainingUnrevealed);
            } else if (ruleId == 9) {
                return Dual::checkBoard(board.getSize(), grid, currentMines, board.getTotalMines(),
                                        remainingUnrevealed);
            } else if (ruleId == 11) {
                return Snake::checkBoard(board.getSize(), grid, currentMines, board.getTotalMines(),
                                         remainingUnrevealed);
            } else if (ruleId == 13) {
                return Balance::checkBoard(board.getSize(), grid, currentMines, board.getTotalMines(),
                                           remainingUnrevealed);
            }
            return true;
        };
        // In combined fields, local D/Q restrictions often reject a branch
        // before the connectedness reachability search.
        const auto& extraRules = board.getAdditionalBoardRules();
        if (board.getBoardRule() != 9 &&
            find(extraRules.begin(), extraRules.end(), 9) != extraRules.end() &&
            !checkRule(9))
            return false;
        if (board.getBoardRule() != 1 &&
            find(extraRules.begin(), extraRules.end(), 1) != extraRules.end() &&
            !checkRule(1))
            return false;
        if (board.getBoardRule() != 5 &&
            find(extraRules.begin(), extraRules.end(), 5) != extraRules.end() &&
            !checkRule(5))
            return false;
        if (!checkRule(board.getBoardRule()))
            return false;
        for (int ruleId : extraRules)
            if (ruleId != 9 && ruleId != 1 && ruleId != 5 && !checkRule(ruleId))
                return false;
        return true;
    }

    bool isValidBoard(int currentMines, int remainingUnrevealed) {
        return isValidGrid(board.getGrid(), currentMines, remainingUnrevealed);
    }

    bool checkAffectedClues(int r, int c) {
        if (r < 0 || r >= (int)clueIndicesByCell.size() || c < 0 || c >= (int)clueIndicesByCell[r].size()) {
            return true;
        }

        for (int clueIndex : clueIndicesByCell[r][c]) {
            if (countCompatiblePatterns(clueCaches[clueIndex]) == 0)
                return false;
        }
        return true;
    }

    int selectBestCell(int step, vector<SearchCell>& order) {
        int bestIndex = step;
        int bestWeight = calculateWeight(order[step].r, order[step].c);
        order[step].weight = bestWeight;

        for (int i = step + 1; i < (int)order.size(); ++i) {
            int weight = calculateWeight(order[i].r, order[i].c);
            order[i].weight = weight;
            if (weight > bestWeight) {
                bestWeight = weight;
                bestIndex = i;
            }
        }

        return bestIndex;
    }

    int estimateBranchSupport(int r, int c, int forcedState) {
        if (r < 0 || r >= (int)clueIndicesByCell.size() || c < 0 || c >= (int)clueIndicesByCell[r].size()) {
            return 1;
        }

        int support = 0;
        for (int clueIndex : clueIndicesByCell[r][c]) {
            support += countCompatiblePatterns(clueCaches[clueIndex], r, c, forcedState);
        }
        return max(1, support);
    }

    bool fillRemainingAndCheck(int step, vector<SearchCell>& order, int state, int finalMineCount) {
        for (int i = step; i < (int)order.size(); ++i) {
            board.setCell(order[i].r, order[i].c, state);
        }

        bool valid = isValidBoard(finalMineCount, 0) && allCluesStillPossible();
        if (valid)
            rememberSolution();

        for (int i = step; i < (int)order.size(); ++i) {
            board.setCell(order[i].r, order[i].c, UNREVEALED);
        }

        return valid;
    }

    bool dfsFindAny(int step, int currentMines, vector<SearchCell>& order) {
        ++searchNodes;
        if (step == (int)order.size()) {
            if (currentMines != board.getTotalMines())
                return false;
            if (!allCluesStillPossible())
                return false;
            rememberSolution();
            return true;
        }

        int remainingSteps = order.size() - step;
        int minesLeft = board.getTotalMines() - currentMines;
        if (minesLeft < 0 || minesLeft > remainingSteps)
            return false;
        if (minesLeft == 0)
            return fillRemainingAndCheck(step, order, SAFE_UNKNOWN, currentMines);
        if (minesLeft == remainingSteps)
            return fillRemainingAndCheck(step, order, MINE, board.getTotalMines());

        int bestIndex = selectBestCell(step, order);
        if (bestIndex != step)
            swap(order[step], order[bestIndex]);

        int r = order[step].r;
        int c = order[step].c;
        bool mineFirst = estimateBranchSupport(r, c, MINE) >= estimateBranchSupport(r, c, SAFE_UNKNOWN);
        if (hasBoardRule(7) && hasBoardRule(5) &&
            min({r, c, board.getSize() - 1 - r, board.getSize() - 1 - c}) > 0)
            mineFirst = false;
        if (hasBoardRule(3) && currentMines > 0) {
            bool touchesMine = false;
            for (int dr = -1; dr <= 1; ++dr)
                for (int dc = -1; dc <= 1; ++dc) {
                    int nr = r + dr, nc = c + dc;
                    if ((dr || dc) && nr >= 0 && nr < board.getSize() && nc >= 0 && nc < board.getSize())
                        touchesMine |= board.getCell(nr, nc) == MINE;
                }
            if (!touchesMine)
                mineFirst = false;
        }

        auto tryMine = [&]() -> bool {
            if (currentMines >= board.getTotalMines())
                return false;
            board.setCell(r, c, MINE);
            if (isValidBoard(currentMines + 1, remainingSteps - 1) && checkAffectedClues(r, c)) {
                if (dfsFindAny(step + 1, currentMines + 1, order)) {
                    board.setCell(r, c, UNREVEALED);
                    return true;
                }
            }
            board.setCell(r, c, UNREVEALED);
            return false;
        };

        auto trySafe = [&]() -> bool {
            board.setCell(r, c, SAFE_UNKNOWN);
            if (isValidBoard(currentMines, remainingSteps - 1) && checkAffectedClues(r, c)) {
                if (dfsFindAny(step + 1, currentMines, order)) {
                    board.setCell(r, c, UNREVEALED);
                    return true;
                }
            }
            board.setCell(r, c, UNREVEALED);
            return false;
        };

        if (mineFirst) {
            if (tryMine() || trySafe()) {
                if (bestIndex != step)
                    swap(order[step], order[bestIndex]);
                return true;
            }
        } else {
            if (trySafe() || tryMine()) {
                if (bestIndex != step)
                    swap(order[step], order[bestIndex]);
                return true;
            }
        }

        if (bestIndex != step)
            swap(order[step], order[bestIndex]);
        return false;
    }

    bool dfsOutsideTriplet(int currentMines, int unknowns) {
        ++searchNodes;
        int size = board.getSize();
        vector<pair<int, int>> trail;
        auto restore = [&]() {
            for (auto [r, c] : trail)
                board.setCell(r, c, UNREVEALED);
        };
        bool changed = false;
        auto assign = [&](int r, int c, int state) {
            int old = board.getCell(r, c);
            if (old != UNREVEALED)
                return (old == MINE) == (state == MINE);
            board.setCell(r, c, state);
            trail.push_back({r, c});
            currentMines += state == MINE;
            --unknowns;
            changed = true;
            return true;
        };
        bool possible = true;
        do {
            changed = false;
            int left = board.getTotalMines() - currentMines;
            if (left < 0 || left > unknowns) {
                possible = false;
                break;
            }
            if (left == 0 || left == unknowns) {
                for (int r = 0; r < size; ++r)
                    for (int c = 0; c < size; ++c)
                        if (board.getCell(r, c) == UNREVEALED)
                            assign(r, c, left == 0 ? SAFE_UNKNOWN : MINE);
            }
            for (const auto& cache : clueCaches) {
                if (cache.usesSight())
                    continue;
                int requiredMines = 0, requiredSafes = 0;
                buildCompatibilityMasks(cache, requiredMines, requiredSafes);
                int all = (1 << (int)cache.neighbors.size()) - 1, any = 0;
                bool supported = false;
                for (int mask : cache.legalMasks) {
                    if ((mask & requiredMines) != requiredMines || (mask & requiredSafes))
                        continue;
                    all &= mask;
                    any |= mask;
                    supported = true;
                }
                if (!supported) {
                    possible = false;
                    break;
                }
                for (int bit = 0; bit < (int)cache.neighbors.size(); ++bit) {
                    auto [r, c] = cache.neighbors[bit];
                    if ((all & (1 << bit)) && !assign(r, c, MINE))
                        possible = false;
                    if (!(any & (1 << bit)) && !assign(r, c, SAFE_UNKNOWN))
                        possible = false;
                }
            }
            if (!possible)
                break;
            static const int directions[4][2] = {{0, 1}, {1, 0}, {1, 1}, {1, -1}};
            for (int r = 0; r < size; ++r) {
                for (int c = 0; c < size; ++c) {
                    for (const auto& dir : directions) {
                        int rr = r + 2 * dir[0], cc = c + 2 * dir[1];
                        if (!Triplet::inBounds(rr, cc, size))
                            continue;
                        int mines = 0, unknownR = -1, unknownC = -1;
                        for (int offset = 0; offset < 3; ++offset) {
                            int nr = r + offset * dir[0], nc = c + offset * dir[1];
                            int state = board.getCell(nr, nc);
                            mines += state == MINE;
                            if (state == UNREVEALED) {
                                unknownR = nr;
                                unknownC = nc;
                            }
                        }
                        if (mines == 3)
                            possible = false;
                        if (mines == 2 && unknownR >= 0)
                            assign(unknownR, unknownC, SAFE_UNKNOWN);
                    }
                    if (r + 1 < size && c + 1 < size) {
                        // Both checkerboard orientations are forbidden by O.
                        for (int orientation = 0; orientation < 2; ++orientation) {
                            int mismatch = 0, undecided = 0, ur = -1, uc = -1, forced = 0;
                            for (int dr = 0; dr <= 1; ++dr) {
                                for (int dc = 0; dc <= 1; ++dc) {
                                    bool forbiddenMine = ((dr == dc) != (orientation != 0));
                                    int state = board.getCell(r + dr, c + dc);
                                    if (state == UNREVEALED) {
                                        ++undecided;
                                        ur = r + dr;
                                        uc = c + dc;
                                        forced = forbiddenMine ? SAFE_UNKNOWN : MINE;
                                    } else {
                                        mismatch += (state == MINE) != forbiddenMine;
                                    }
                                }
                            }
                            if (!mismatch && !undecided)
                                possible = false;
                            if (!mismatch && undecided == 1)
                                assign(ur, uc, forced);
                        }
                    }
                }
            }
        } while (possible && changed);
        if (!possible || !isValidBoard(currentMines, unknowns) || !allCluesStillPossible()) {
            restore();
            return false;
        }
        if (!unknowns) {
            rememberSolution();
            restore();
            return true;
        }
        int bestR = -1, bestC = -1, bestWeight = numeric_limits<int>::min();
        for (int r = 0; r < size; ++r) {
            for (int c = 0; c < size; ++c) {
                if (board.getCell(r, c) != UNREVEALED)
                    continue;
                int weight = calculateWeight(r, c);
                if (weight > bestWeight) {
                    bestWeight = weight;
                    bestR = r;
                    bestC = c;
                }
            }
        }
        bool mineFirst = bestR == 0 || bestC == 0 || bestR == size - 1 || bestC == size - 1;
        for (int attempt = 0; attempt < 2; ++attempt) {
            bool mine = attempt == 0 ? mineFirst : !mineFirst;
            board.setCell(bestR, bestC, mine ? MINE : SAFE_UNKNOWN);
            bool found = dfsOutsideTriplet(currentMines + mine, unknowns - 1);
            board.setCell(bestR, bestC, UNREVEALED);
            if (found) {
                restore();
                return true;
            }
        }
        restore();
        return false;
    }

    bool hasAnySolution(bool saveWitness = true) {
        retainWitness = saveWitness;
        refreshClueCaches();

        vector<SearchCell> order;
        int size = board.getSize();
        const auto& grid = board.getGrid();
        int initialMines = 0;
        int remainingUnrevealed = 0;

        for (int i = 0; i < size; ++i) {
            for (int j = 0; j < size; ++j) {
                if (grid[i][j] == MINE)
                    initialMines++;
                else if (grid[i][j] == UNREVEALED) {
                    remainingUnrevealed++;
                    order.push_back({i, j, 0});
                }
            }
        }

        if (!isValidBoard(initialMines, remainingUnrevealed))
            return false;
        if (!allCluesStillPossible())
            return false;

        if (hasBoardRule(7) && hasBoardRule(5))
            return dfsOutsideTriplet(initialMines, remainingUnrevealed);

        for (auto& cell : order) {
            cell.weight = calculateWeight(cell.r, cell.c);
        }

        sort(order.begin(), order.end(), [](const SearchCell& a, const SearchCell& b) { return a.weight > b.weight; });

        return dfsFindAny(0, initialMines, order);
    }

    void recordHistoryMove(int r, int c, int prevState, int prevRule, const string& prevClueText, bool prevGiven) {
        history.push_back({r, c, prevState, prevRule, prevClueText, prevGiven, board.getCell(r, c), board.getRule(r, c),
                           board.getClueText(r, c), board.getIsGiven(r, c)});
    }

    bool undoLastMove() {
        if (history.empty())
            return false;

        HistoryMove move = history.back();
        history.pop_back();
        board.setCell(move.r, move.c, move.prevState);
        board.setRule(move.r, move.c, move.prevRule);
        board.setClueText(move.r, move.c, move.prevClueText);
        board.setGiven(move.r, move.c, move.prevGiven);
        return true;
    }

  public:
    ContradictionSolver(MinesweeperBoard& b) : board(b) {}

    // A yes/no feasibility check never needs to copy the completed grid.
    bool hasSolution() { return hasAnySolution(false); }

    // DFS restores the input board on return. Only use a witness produced by
    // this search, never a compatible layout cached for an earlier position.
    optional<vector<vector<int>>> findSolution() {
        solutionWitnesses.clear();
        if (!hasAnySolution()) return nullopt;
        return std::move(solutionWitnesses.at(0));
    }

    unsigned long long getSearchNodes() const { return searchNodes; }

    // Expose local support under each assumption, without exposing a solution
    // or the private search state. Sight rules return feasibility (0 or 1).
    template<class Visitor>
    void visitCandidateSupport(Visitor visit) {
        refreshClueCaches();
        for (const auto& clue : clueCaches) {
            for (auto [r, c] : clue.neighbors) {
                if (board.getCell(r, c) != UNREVEALED) continue;
                visit(r, c, clue.r, clue.c, clue.clue, clue.usesSight(),
                      countCompatiblePatterns(clue, r, c, MINE),
                      countCompatiblePatterns(clue, r, c, SAFE_UNKNOWN));
            }
        }
    }

    ForcedMoveAnalysis findForcedMoves(bool stopAfterFirstSafe = true, const vector<double>& risk = {}) {
        ForcedMoveAnalysis result;
        searchNodes = 0;
        solutionWitnesses.clear();
        int size = board.getSize();
        if (!risk.empty() && (risk.size() != size_t(size * size) ||
            !all_of(risk.begin(), risk.end(), [](double v) { return isfinite(v); })))
            throw invalid_argument("invalid candidate scores");
        auto considerSafe = [&](int r, int c) {
            if (result.safeCells.empty()) result.safeCells.emplace_back(r, c);
            else if (!risk.empty()) {
                auto [y, x] = result.safeCells.front();
                if (risk[r * size + c] < risk[y * size + x]) result.safeCells.front() = {r, c};
            }
        };
        auto checkCompletedClues = [&]() {
            refreshClueCaches();
            int mines = 0, unknowns = 0;
            for (const auto& row : board.getGrid())
                for (int state : row) {
                    mines += state == MINE;
                    unknowns += state == UNREVEALED;
                }
            if (!isValidBoard(mines, unknowns) || !allCluesStillPossible()) {
                result.consistent = false;
                return true;
            }
            auto safe = safeNextToCompletedClue(risk);
            if (safe.first < 0)
                return false;
            // The clue itself proves this cell safe; no whole-board witness
            // search is needed before opening its remaining neighbors.
            result.consistent = true;
            result.safeCells.clear();
            result.safeCells.push_back(safe);
            return true;
        };
        auto validateLocalSafe = [&]() {
            refreshClueCaches();
            int currentMines = 0, remainingUnknown = 0;
            for (const auto& row : board.getGrid())
                for (int state : row) {
                    currentMines += state == MINE;
                    remainingUnknown += state == UNREVEALED;
                }
            result.consistent = isValidBoard(currentMines, remainingUnknown) && allCluesStillPossible();
            if (!result.consistent)
                result.safeCells.clear();
        };
        if (stopAfterFirstSafe && checkCompletedClues())
            return result;
        if (stopAfterFirstSafe && hasBoardRule(5)) {
            // A third mine in any horizontal, vertical, or diagonal run is
            // immediately impossible. Check this before O+T lookahead or DFS.
            for (int r = 0; r < size; ++r) {
                for (int c = 0; c < size; ++c) {
                    if (board.getCell(r, c) != UNREVEALED)
                        continue;
                    board.setCell(r, c, MINE);
                    bool forbidden = Triplet::hasThreeMinesInLine(size, board.getGrid());
                    board.setCell(r, c, UNREVEALED);
                    if (forbidden) {
                        result.safeCells.push_back({r, c});
                        validateLocalSafe();
                        return result;
                    }
                }
            }
        }
        bool outsideTripletCenterTheorem =
            (size == 7 && board.getTotalMines() == 20) ||
            (size == 8 && board.getTotalMines() == 26);
        if (stopAfterFirstSafe && outsideTripletCenterTheorem &&
            board.getAdditionalBoardRules().size() == 1 && hasBoardRule(7) && hasBoardRule(5) &&
            board.getBoardRule() != board.getAdditionalBoardRules().front()) {
            // Exact global theorems, independent of revealed clues: the 7x7
            // center and all four 8x8 centers cannot be mines. The 8x8 cells
            // are symmetric; tests/ProbeOT.py verifies one representative.
            for (int r = (size - 1) / 2; r <= size / 2; ++r)
                for (int c = (size - 1) / 2; c <= size / 2; ++c)
                    if (board.getCell(r, c) == UNREVEALED)
                        result.safeCells.push_back({r, c});
            if (!result.safeCells.empty()) {
                result.consistent = true;
                return result;
            }
        }
        if (stopAfterFirstSafe) {
            // Propagate deductions that need only local clues or field rules
            // before searching the entire board. A locally proven safe cell
            // does not need an expensive whole-board witness search.
            bool hasQuadRule = board.getBoardRule() == 1 ||
                               find(board.getAdditionalBoardRules().begin(),
                                    board.getAdditionalBoardRules().end(), 1) !=
                                   board.getAdditionalBoardRules().end();
            bool changed;
            do {
                changed = false;
                refreshClueCaches();
                if (!allCluesStillPossible()) {
                    result.consistent = false;
                    return result;
                }
                int currentMines = 0, remainingUnknown = 0;
                for (const auto& row : board.getGrid())
                    for (int state : row) {
                        currentMines += state == MINE;
                        remainingUnknown += state == UNREVEALED;
                    }
                for (int r = 0; r < size; ++r) {
                    for (int c = 0; c < size; ++c) {
                        if (board.getCell(r, c) != UNREVEALED)
                            continue;
                        bool mineImpossible = false, safeImpossible = false;
                        for (int index : clueIndicesByCell[r][c]) {
                            const auto& cache = clueCaches[index];
                            mineImpossible |= countCompatiblePatterns(cache, r, c, MINE) == 0;
                            safeImpossible |= countCompatiblePatterns(cache, r, c, SAFE_UNKNOWN) == 0;
                        }
                        if (hasBoardRule(3)) {
                            board.setCell(r, c, SAFE_UNKNOWN);
                            safeImpossible |= !Connected::checkBoard(
                                size, board.getGrid(), currentMines, board.getTotalMines(),
                                remainingUnknown - 1);
                            board.setCell(r, c, MINE);
                            mineImpossible |= !Connected::checkBoard(
                                size, board.getGrid(), currentMines + 1, board.getTotalMines(),
                                remainingUnknown - 1);
                            board.setCell(r, c, UNREVEALED);
                        }
                        if ((hasBoardRule(7) && hasBoardRule(5)) || hasBoardRule(RequiredTriplet::ruleId) ||
                            hasBoardRule(Battleship::ruleId) || hasBoardRule(Unary::ruleId)) {
                            // One-cell lookahead combines Outside topology,
                            // Triplet line capacity and the remaining mine
                            // budget before any full-board enumeration.
                            board.setCell(r, c, SAFE_UNKNOWN);
                            safeImpossible |= !isValidBoard(currentMines, remainingUnknown - 1);
                            board.setCell(r, c, MINE);
                            mineImpossible |= !isValidBoard(currentMines + 1, remainingUnknown - 1);
                            board.setCell(r, c, UNREVEALED);
                        } else if (hasBoardRule(5)) {
                            board.setCell(r, c, MINE);
                            mineImpossible |= Triplet::hasThreeMinesInLine(size, board.getGrid());
                            board.setCell(r, c, UNREVEALED);
                        }
                        if (mineImpossible && safeImpossible) {
                            result.consistent = false;
                            return result;
                        }
                        if (mineImpossible) considerSafe(r, c);
                        if (safeImpossible) {
                            if (find(result.safeCells.begin(), result.safeCells.end(), make_pair(r, c)) !=
                                result.safeCells.end()) {
                                result.consistent = false;
                                return result;
                            }
                            board.setCell(r, c, MINE);
                            result.mines.push_back({r, c});
                            changed = true;
                            ++currentMines;
                            --remainingUnknown;
                        }
                    }
                }
                if (!result.safeCells.empty()) {
                    validateLocalSafe();
                    return result;
                }
                // Two nearby clues can force a cell even when neither clue
                // does so alone (notably adjacent 1/3 clues). Join their
                // legal local patterns on shared cells. With T, also reject
                // pairs that jointly create a forbidden three-mine line.
                for (int first = 0; first < (int)clueCaches.size(); ++first) {
                    const auto& a = clueCaches[first];
                    if (a.usesSight())
                        continue;
                    for (int second = first + 1; second < (int)clueCaches.size(); ++second) {
                        const auto& b = clueCaches[second];
                        if (b.usesSight())
                            continue;
                        vector<pair<int, int>> cells = a.neighbors;
                        vector<int> bToUnion;
                        vector<int> unionToB(cells.size(), -1);
                        bool overlaps = false;
                        for (auto cell : b.neighbors) {
                            auto it = find(cells.begin(), cells.end(), cell);
                            if (it == cells.end()) {
                                bToUnion.push_back((int)cells.size());
                                unionToB.push_back((int)bToUnion.size() - 1);
                                cells.push_back(cell);
                            } else {
                                overlaps = true;
                                bToUnion.push_back((int)(it - cells.begin()));
                            }
                        }
                        if (!overlaps && !(hasBoardRule(7) && hasBoardRule(5) &&
                            max(abs(a.r - b.r), abs(a.c - b.c)) <= 4))
                            continue;
                        int aMines = 0, aSafes = 0, bMines = 0, bSafes = 0;
                        buildCompatibilityMasks(a, aMines, aSafes);
                        buildCompatibilityMasks(b, bMines, bSafes);
                        vector<int> validA, validB;
                        for (int mask : a.legalMasks)
                            if ((mask & aMines) == aMines && !(mask & aSafes))
                                validA.push_back(mask);
                        for (int mask : b.legalMasks)
                            if ((mask & bMines) == bMines && !(mask & bSafes))
                                validB.push_back(mask);
                        vector<bool> canMine(cells.size(), false), canSafe(cells.size(), false);
                        bool anyPair = false;
                        int pairBaseMines = 0, pairBaseUnknown = 0;
                        for (const auto& row : board.getGrid())
                            for (int state : row) {
                                pairBaseMines += state == MINE;
                                pairBaseUnknown += state == UNREVEALED;
                            }
                        for (int maskA : validA) {
                            for (int maskB : validB) {
                                bool agrees = true;
                                for (int bit = 0; bit < (int)b.neighbors.size(); ++bit) {
                                    int unionBit = bToUnion[bit];
                                    if (unionBit < (int)a.neighbors.size() &&
                                        ((maskA >> unionBit) & 1) != ((maskB >> bit) & 1)) {
                                        agrees = false;
                                        break;
                                    }
                                }
                                if (!agrees)
                                    continue;
                                {
                                    auto trial = board.getGrid();
                                    int addedMines = 0, assignedUnknown = 0;
                                    for (int bit = 0; bit < (int)cells.size(); ++bit) {
                                        bool mine = bit < (int)a.neighbors.size()
                                                        ? (maskA >> bit) & 1
                                                        : (maskB >> unionToB[bit]) & 1;
                                        int& state = trial[cells[bit].first][cells[bit].second];
                                        if (state == UNREVEALED) {
                                            ++assignedUnknown;
                                            addedMines += mine;
                                            state = mine ? MINE : SAFE_UNKNOWN;
                                        }
                                    }
                                    bool legal = hasBoardRule(7) && hasBoardRule(5)
                                        ? isValidGrid(trial, pairBaseMines + addedMines,
                                                      pairBaseUnknown - assignedUnknown)
                                        : (!hasBoardRule(5) || !Triplet::hasThreeMinesInLine(size, trial));
                                    if (!legal)
                                        continue;
                                }
                                anyPair = true;
                                for (int bit = 0; bit < (int)cells.size(); ++bit) {
                                    bool mine = bit < (int)a.neighbors.size()
                                                    ? (maskA >> bit) & 1
                                                    : (maskB >> unionToB[bit]) & 1;
                                    (mine ? canMine : canSafe)[bit] = true;
                                }
                            }
                        }
                        if (!anyPair) {
                            result.consistent = false;
                            return result;
                        }
                        for (int bit = 0; bit < (int)cells.size(); ++bit) {
                            auto [r, c] = cells[bit];
                            if (board.getCell(r, c) != UNREVEALED)
                                continue;
                            if (!canMine[bit]) {
                                considerSafe(r, c);
                            } else if (!canSafe[bit]) {
                                if (find(result.safeCells.begin(), result.safeCells.end(), make_pair(r, c)) !=
                                    result.safeCells.end()) {
                                    result.consistent = false;
                                    return result;
                                }
                                board.setCell(r, c, MINE);
                                result.mines.push_back({r, c});
                                changed = true;
                            }
                        }
                        if (!result.safeCells.empty()) {
                            validateLocalSafe();
                            return result;
                        }
                    }
                }
                if (hasQuadRule) {
                    for (int r = 0; r + 1 < size; ++r) {
                        for (int c = 0; c + 1 < size; ++c) {
                            bool hasMine = false;
                            int unknownCount = 0, unknownR = -1, unknownC = -1;
                            for (int dr = 0; dr <= 1; ++dr) {
                                for (int dc = 0; dc <= 1; ++dc) {
                                    int state = board.getCell(r + dr, c + dc);
                                    hasMine |= state == MINE;
                                    if (state == UNREVEALED) {
                                        ++unknownCount;
                                        unknownR = r + dr;
                                        unknownC = c + dc;
                                    }
                                }
                            }
                            if (hasMine)
                                continue;
                            if (unknownCount == 0) {
                                result.consistent = false;
                                return result;
                            }
                            if (unknownCount == 1) {
                                board.setCell(unknownR, unknownC, MINE);
                                result.mines.push_back({unknownR, unknownC});
                                changed = true;
                            }
                        }
                    }
                }
            } while (changed);
        }
        if (stopAfterFirstSafe && checkCompletedClues())
            return result;
        if (stopAfterFirstSafe && !result.safeCells.empty()) {
            // Local clue-pattern exhaustion, T's forbidden third mine, and
            // field-rule one-cell lookahead are all direct proofs. Check the
            // propagated partial board, then return without enumerating a
            // complete mine placement.
            validateLocalSafe();
            return result;
        }
        // The first cell's mine/safe probes will also establish a witness
        // for the current board. Running a separate whole-board search here
        // repeats the expensive work, especially on sparse O+T boards.
        refreshClueCaches();
        int knownMines = 0, remainingUnknown = 0;
        for (const auto& row : board.getGrid())
            for (int state : row) {
                knownMines += state == MINE;
                remainingUnknown += state == UNREVEALED;
            }
        result.consistent = isValidBoard(knownMines, remainingUnknown) && allCluesStillPossible();
        if (!result.consistent)
            return result;
        bool addedMine = false;
        do {
            addedMine = false;
            vector<SearchCell> scanOrder;
            refreshClueCaches();

            for (int r = 0; r < size; ++r) {
                for (int c = 0; c < size; ++c) {
                    if (board.getCell(r, c) == UNREVEALED) {
                        scanOrder.push_back({r, c, calculateWeight(r, c)});
                    }
                }
            }

            const auto* seedWitness = solutionWitnesses.empty() ? nullptr : &solutionWitnesses.front();
            sort(scanOrder.begin(), scanOrder.end(),
                 [&](const SearchCell& a, const SearchCell& b) {
                     if (seedWitness) {
                         bool aMine = (*seedWitness)[a.r][a.c] == MINE;
                         bool bMine = (*seedWitness)[b.r][b.c] == MINE;
                         if (aMine != bMine)
                             return !aMine;
                     }
                     // Preserve the frontier and high-pressure heuristics.
                     // Rank probes within each group, never change feasibility.
                     if (!risk.empty() && a.weight / 1000 == b.weight / 1000) {
                         double x = risk[a.r * size + a.c], y = risk[b.r * size + b.c];
                         if (x != y) return x < y;
                     }
                     return a.weight > b.weight;
                 });

            for (const auto& cell : scanOrder) {
                int r = cell.r;
                int c = cell.c;
                if (board.getCell(r, c) != UNREVEALED)
                    continue;

                board.setCell(r, c, MINE);
                bool canBeMine = hasCompatibleWitness() || hasAnySolution();
                board.setCell(r, c, SAFE_UNKNOWN);
                bool canBeSafe = hasCompatibleWitness() || hasAnySolution();
                board.setCell(r, c, UNREVEALED);

                if (!canBeMine && !canBeSafe) {
                    result.consistent = false;
                    return result;
                }

                if (canBeMine && !canBeSafe) {
                    board.setCell(r, c, MINE);
                    result.mines.push_back({r, c});
                    addedMine = true;
                } else if (!canBeMine && canBeSafe) {
                    result.safeCells.push_back({r, c});
                    if (stopAfterFirstSafe)
                        return result;
                }
            }
        } while (addedMine);

        return result;
    }

    void execute() {
        int size = board.getSize();
        clearScreen();
        board.printBoard();

        int lastDeducedR = -1;
        int lastDeducedC = -1;
        string statusMessage;

        while (true) {
            refreshClueCaches();
            int knownMines = 0, unopened = 0;
            for (const auto& row : board.getGrid())
                for (int state : row) {
                    knownMines += state == MINE;
                    unopened += state == UNREVEALED;
                }
            if (!isValidBoard(knownMines, unopened) || !allCluesStillPossible()) {
                board.clearMessageArea();
                cout << "[Fatal Error] The current board state violates a rule!\n";
                cout << "Please ensure the input clues don't contradict each other.\n";
                break;
            }

            int unrevealedCount = 0;
            for (int r = 0; r < size; ++r) {
                for (int c = 0; c < size; ++c) {
                    if (board.getCell(r, c) == UNREVEALED)
                        unrevealedCount++;
                }
            }
            if (unrevealedCount == 0) {
                board.clearMessageArea();
                cout << "[Solver] Puzzle completely solved! Congratulations!\n";
                break;
            }

            board.clearMessageArea();
            if (!statusMessage.empty()) {
                cout << statusMessage << "\n";
                statusMessage.clear();
            }
            if (lastDeducedR != -1) {
                cout << "Enter clue for (" << lastDeducedR + 1 << ", " << (char)('A' + lastDeducedC)
                     << ") directly (e.g. '3'), OR enter full coords (e.g. '1 A 3').\n";
            } else {
                cout << "Enter coordinates (Row 1-8, Col A-H) and clue (*, ?, 0-9, a-f). E.g. '1 A 3'\n";
            }
            cout << "[Enter]=AI | z=Undo | p=Pass/Exit\n";
            cout << "Action: ";

            string line;
            if (!getline(cin, line))
                continue;

            if (line == "p" || line == "P") {
                board.clearMessageArea();
                cout << "[Solver] Puzzle marked as Passed! Exiting current game...\n";
                break;
            }

            if (line == "z" || line == "Z") {
                lastDeducedR = -1;
                if (undoLastMove()) {
                    board.printBoard();
                    statusMessage = "[Solver] Undid the last input.";
                } else {
                    statusMessage = "[Solver] Nothing to undo.";
                }
                continue;
            }

            bool hasOnlyWhitespace = all_of(line.begin(), line.end(), [](unsigned char ch) { return isspace(ch); });
            if (hasOnlyWhitespace && lastDeducedR != -1) {
                line = "?";
            } else if (hasOnlyWhitespace) {
                lastDeducedR = -1;
                vector<vector<int>> deducedGrid(size, vector<int>(size, UNREVEALED));
                auto startTime = chrono::high_resolution_clock::now();
                board.clearMessageArea();
                cout << "[Solver] Scanning...\n";
                ForcedMoveAnalysis analysis = findForcedMoves(true);
                if (!analysis.consistent) {
                    board.clearMessageArea();
                    cout << "[Fatal Error] The current board state has NO valid solutions!\n";
                    return;
                }
                // findForcedMoves commits proven mines. Reapply them through
                // the CLI history so z/Undo retains its previous behavior.
                for (auto [r, c] : analysis.mines)
                    board.setCell(r, c, UNREVEALED);
                for (auto [r, c] : analysis.mines) {
                    int prevRule = board.getRule(r, c);
                    string prevClueText = board.getClueText(r, c);
                    bool prevGiven = board.getIsGiven(r, c);
                    board.setCell(r, c, MINE);
                    board.setRule(r, c, -999);
                    board.setClueText(r, c, "");
                    board.setGiven(r, c, true);
                    recordHistoryMove(r, c, UNREVEALED, prevRule, prevClueText, prevGiven);
                }
                if (!analysis.safeCells.empty()) {
                    lastDeducedR = analysis.safeCells.front().first;
                    lastDeducedC = analysis.safeCells.front().second;
                    deducedGrid[lastDeducedR][lastDeducedC] = SAFE_UNKNOWN;
                    board.printBoard(&deducedGrid);
                } else {
                    board.printBoard();
                }
                auto duration = chrono::duration_cast<chrono::milliseconds>(
                    chrono::high_resolution_clock::now() - startTime).count();
                statusMessage = "[Solver] Done in " + to_string(duration) + " ms. " +
                                (analysis.safeCells.empty() ? "No forced safe move." : "Safe cell found.");
                continue;
            }

            stringstream ss(line);
            vector<string> tokens;
            string token;
            while (ss >> token) {
                tokens.push_back(token);
            }

            if (tokens.empty()) {
                statusMessage = "[Error] Invalid input format.";
                continue;
            }

            int inputRow = -1, inputCol = -1;
            string clueText = "?";

            if (tokens.size() > 3) {
                statusMessage = "[Error] Invalid input format.";
                continue;
            }

            if (tokens.size() >= 2) {
                if (!parseOneBasedIndex(tokens[0], inputRow) || !parseColumnToken(tokens[1], inputCol)) {
                    statusMessage = "[Error] Invalid input format.";
                    continue;
                }

                if (tokens.size() == 3)
                    clueText = tokens[2];
                lastDeducedR = -1;
            } else {
                if (lastDeducedR != -1) {
                    inputRow = lastDeducedR;
                    inputCol = lastDeducedC;
                    clueText = tokens[0];
                    lastDeducedR = -1;
                } else {
                    statusMessage = "[Error] Expected Row Col Clue.";
                    continue;
                }
            }

            if (inputRow < 0 || inputRow >= size || inputCol < 0 || inputCol >= size) {
                statusMessage = "[Error] Coordinates out of bounds.";
                continue;
            }

            int prevState = board.getCell(inputRow, inputCol);
            bool prevGiven = board.getIsGiven(inputRow, inputCol);
            int prevRule = board.getRule(inputRow, inputCol);
            string prevClueText = board.getClueText(inputRow, inputCol);

            int parsedClue = -1;
            vector<int> wallGroups;
            int wallTotalMines = 0;
            bool isMineInput = clueText == "*";
            bool isSafeInput = clueText == "?";
            int clueRule = board.getDefaultClueRule();
            if (board.hasAnnotatedClues() && !isMineInput && !isSafeInput) {
                if (clueText.size() < 3 || clueText[1] != ':' ||
                    (clueRule = getHashtagClueRule(clueText[0])) == -999) {
                    statusMessage = "[Error] # clues require RULE:VALUE, e.g. W:112 or N:1.";
                    continue;
                }
                clueText = clueText.substr(2);
            }
            bool isWallClue = clueRule == 6 && Wall::parseClue(clueText, wallGroups, wallTotalMines);
            bool isNumericClue = clueRule != 6 && parseNumericClue(clueText, parsedClue);
            if (clueRule == SightDifference::ruleId && !isMineInput && !isSafeInput) {
                if (!SightDifference::parse(clueText, parsedClue) || abs(parsedClue) >= size) {
                    statusMessage = "[Error] E' needs 0, V1..V7 (vertical) or H1..H7 (horizontal).";
                    continue;
                }
                parsedClue = abs(parsedClue);
                isNumericClue = true;
            }
            bool isUnknownClue = !isMineInput && !isSafeInput && !isWallClue && !isNumericClue;
            if (isUnknownClue) {
                if (board.hasAnnotatedClues()) {
                    statusMessage = "[Error] Invalid # clue value.";
                    continue;
                }
                clueText = "?";
                isSafeInput = true;
            }

            if (isMineInput) {
                board.setCell(inputRow, inputCol, MINE);
                board.setRule(inputRow, inputCol, -999);
                board.setClueText(inputRow, inputCol, "");
            } else if (isWallClue) {
                board.setCell(inputRow, inputCol, wallTotalMines);
                board.setRule(inputRow, inputCol, clueRule);
                board.setClueText(inputRow, inputCol, Wall::formatGroups(wallGroups));
            } else if (isNumericClue) {
                board.setCell(inputRow, inputCol, parsedClue);
                board.setRule(inputRow, inputCol, clueRule);
                board.setClueText(inputRow, inputCol, clueText);
            } else if (isSafeInput) {
                board.setCell(inputRow, inputCol, SAFE_UNKNOWN);
                board.setRule(inputRow, inputCol, -999);
                board.setClueText(inputRow, inputCol, "");
            } else {
                statusMessage = "[Error] Invalid input format.";
                continue;
            }

            board.setGiven(inputRow, inputCol, true);

            if (!hasAnySolution()) {
                statusMessage = string("[Warning] '") + clueText + "' at (" + to_string(inputRow + 1) + ", " +
                                (char)('A' + inputCol) + ") causes a paradox. Reverted.";
                board.setCell(inputRow, inputCol, prevState);
                board.setGiven(inputRow, inputCol, prevGiven);
                board.setRule(inputRow, inputCol, prevRule);
                board.setClueText(inputRow, inputCol, prevClueText);
            } else {
                recordHistoryMove(inputRow, inputCol, prevState, prevRule, prevClueText, prevGiven);
                board.printBoard();
            }
        }
    }
};

constexpr int DEFAULT_RUN_TIMES = 9999;

struct GraphicModeInfo {
    char symbol = '?';
    int ruleId = -999;
    const char* name = "Unknown";
    int maxNumericClue = 8;
    bool wallClues = false;
    bool multipleColoring = false;
    int fieldRuleId = -999;
    bool perClueRules = false;
    bool extendedAnnotations = false;
    vector<int> additionalFieldRuleIds;
    int additionalClueRuleId = -999;

    GraphicModeInfo() = default;
    GraphicModeInfo(char s, int rule, const char* ruleName, int maximumClue,
                    bool wall, bool coloring, int field = -999, bool annotated = false,
                    vector<int> extraFields = {})
        : symbol(s), ruleId(rule), name(ruleName), maxNumericClue(maximumClue),
          wallClues(wall), multipleColoring(coloring), fieldRuleId(field),
          perClueRules(annotated), additionalFieldRuleIds(std::move(extraFields)) {}
};

inline bool isClueRule(int id) {
    return id == 0 || id == 2 || id == 4 || id == 6 || id == 8 || id == 10 || id == 12 || id == 14 ||
           id == Knight::ruleId || id == MiniCross::ruleId || id == LongestWall::ruleId ||
           id == SightDifference::ruleId;
}

inline bool isFieldRule(int id) {
    return id == 1 || id == 3 || id == 5 || id == 7 || id == 9 || id == 11 || id == 13 ||
           id == AntiKnight::ruleId || id == Horizontal::ruleId || id == Unary::ruleId ||
           id == Battleship::ruleId || id == RequiredTriplet::ruleId;
}

inline bool getGraphicModeInfo(char requestedMode, GraphicModeInfo& info) {
    char mode = toupper((unsigned char)requestedMode);
    switch (mode) {
    case 'K': info = {'K', Knight::ruleId, "Knight", 8, false, false}; return true;
    case 'A': info = {'A', AntiKnight::ruleId, "Anti-knight", 8, false, false}; return true;
    case 'H': info = {'H', Horizontal::ruleId, "Horizontal", 8, false, false}; return true;
    case 'U': info = {'U', Unary::ruleId, "Unary", 8, false, false}; return true;
    case 'V':
        info = {'V', 0, "Vanilla", 8, false, false};
        return true;
    case 'Q':
        info = {'Q', 1, "Quad", 8, false, false};
        return true;
    case 'M':
        info = {'M', 2, "Multiple", 12, false, true};
        return true;
    case 'C':
        info = {'C', 3, "Connected", 8, false, false};
        return true;
    case 'L':
        info = {'L', 4, "Liar", 8, false, false};
        return true;
    case 'T':
        info = {'T', 5, "Triplet", 8, false, false};
        return true;
    case 'W':
        info = {'W', 6, "Wall", 8, true, false};
        return true;
    case 'O':
        info = {'O', 7, "Outside", 8, false, false};
        return true;
    case 'N':
        info = {'N', 8, "Negation", 8, false, true};
        return true;
    case 'D':
        info = {'D', 9, "Dual", 8, false, false};
        return true;
    case 'X':
        info = {'X', 10, "Cross", 8, false, false};
        return true;
    case 'S':
        info = {'S', 11, "Snake", 8, false, false};
        return true;
    case 'P':
        info = {'P', 12, "Partition", 4, false, false};
        return true;
    case 'B':
        info = {'B', 13, "Balance", 8, false, false};
        return true;
    case 'E':
        info = {'E', 14, "Eyesight", 15, false, false};
        return true;
    case '#':
        info = {'#', -2, "Hashtag", 15, false, false, -999, true};
        return true;
    case '&':
        info = {'&', -2, "Hashtag Combined", 15, false, false, -999, true};
        return true;
    default:
        return false;
    }
}

inline bool getGraphicModeInfo(string label, GraphicModeInfo& info) {
    if (label.size() == 1) return getGraphicModeInfo(label[0], info);
    if (label.size() != 2 || label[1] != '\'') return false;
    switch (toupper(static_cast<unsigned char>(label[0]))) {
    case 'X': info = {'X', MiniCross::ruleId, "Mini Cross", 4, false, false}; return true;
    case 'W': info = {'W', LongestWall::ruleId, "Longest Wall", 8, false, false}; return true;
    case 'E': info = {'E', SightDifference::ruleId, "Eyesight'", 7, false, false}; return true;
    case 'D': info = {'D', Battleship::ruleId, "Battleship", 8, false, false}; return true;
    case 'T': info = {'T', RequiredTriplet::ruleId, "Triplet'", 8, false, false}; return true;
    default: return false;
    }
}

inline vector<string> splitRuleLabels(string_view text) {
    vector<string> labels;
    while (!text.empty()) {
        size_t length = text.size() > 1 && text[1] == '\'' ? 2 : 1;
        labels.emplace_back(text.substr(0, length));
        text.remove_prefix(length);
    }
    return labels;
}

inline bool configureCombinedRule(const string& pair, GraphicModeInfo& info, string& error) {
    auto labels = splitRuleLabels(pair);
    if (labels.size() != 2) {
        error = "Combined mode needs exactly two rules.";
        return false;
    }
    GraphicModeInfo first, second;
    if (!getGraphicModeInfo(labels[0], first) || !getGraphicModeInfo(labels[1], second)) {
        error = "Both combined rules must be implemented rule letters.";
        return false;
    }
    GraphicModeInfo clue, field;
    if (isClueRule(first.ruleId) && isFieldRule(second.ruleId)) {
        clue = first;
        field = second;
    } else if (isClueRule(second.ruleId) && isFieldRule(first.ruleId)) {
        clue = second;
        field = first;
    } else if (isFieldRule(first.ruleId) && isFieldRule(second.ruleId)) {
        // Field-only combinations keep the ordinary V clue semantics while
        // both independent whole-board restrictions are enforced.
        getGraphicModeInfo('V', info);
        info.symbol = '+';
        info.name = "Combined fields";
        info.fieldRuleId = first.ruleId;
        info.additionalFieldRuleIds = {second.ruleId};
        return true;
    } else if (isClueRule(first.ruleId) && isClueRule(second.ruleId)) {
        // Scope (X/E), aggregation (N/P/W), weighting (M), then offset (L)
        // compose on one displayed clue. Reject pairs whose operators have
        // no unambiguous shared numeric meaning.
        int a = first.ruleId, b = second.ruleId;
        bool incompatible = a >= Knight::ruleId || b >= Knight::ruleId ||
                            a == b || (a == 10 && b == 14) || (a == 14 && b == 10) ||
                            (a == 6 || b == 6) ||
                            ((a == 12 || b == 12) && (a == 2 || b == 2 || a == 8 || b == 8 ||
                                                          a == 10 || b == 10 || a == 14 || b == 14)) ||
                            ((a == 14 || b == 14) && (a == 2 || b == 2 || a == 8 || b == 8)) ||
                            ((a == 8 || b == 8) && (a == 12 || b == 12));
        if (incompatible) {
            error = "This pair of clue operators has no supported single-number composition.";
            return false;
        }
        info = first;
        info.symbol = '+';
        info.name = "Combined clues";
        info.additionalClueRuleId = b;
        info.maxNumericClue = 15;
        info.multipleColoring = first.multipleColoring || second.multipleColoring;
        return true;
    } else {
        error = "Unsupported combined rule pair.";
        return false;
    }
    info = clue;
    info.symbol = '+';
    info.name = "Combined";
    info.fieldRuleId = field.ruleId;
    return true;
}

inline bool configureHashtagCombined(const string& fieldSymbol, GraphicModeInfo& info, string& error) {
    GraphicModeInfo field;
    if (!getGraphicModeInfo(fieldSymbol, field) || !isFieldRule(field.ruleId)) {
        error = "& requires a supported field rule.";
        return false;
    }
    getGraphicModeInfo('&', info);
    info.fieldRuleId = field.ruleId;
    return true;
}

inline bool configureHashtagCombined(char fieldSymbol, GraphicModeInfo& info, string& error) {
    return configureHashtagCombined(string(1, fieldSymbol), info, error);
}

inline string combinedRuleLabel(const GraphicModeInfo& info) {
    if (info.perClueRules) {
        string label(1, info.symbol);
        if (info.extendedAnnotations) label += '\'';
        if (info.fieldRuleId >= 0) label += getRuleLabel(info.fieldRuleId);
        return label;
    }
    if (info.additionalClueRuleId >= 0)
        return "+" + getRuleLabel(info.ruleId) + getRuleLabel(info.additionalClueRuleId);
    if (info.fieldRuleId < 0)
        return getRuleLabel(info.ruleId);
    if (!info.additionalFieldRuleIds.empty()) {
        string label = "+" + getRuleLabel(info.fieldRuleId);
        for (int ruleId : info.additionalFieldRuleIds)
            label += getRuleLabel(ruleId);
        return label;
    }
    return "+" + getRuleLabel(info.ruleId) + getRuleLabel(info.fieldRuleId);
}
