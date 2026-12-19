// One request per process. A timeout or nonzero exit is never a proof.
// stdin: rule size mines bank_tokens progress action [indices, o13 f17 for batch, or hint weights]
// stdout: verdict index witness progress, then one token per visible cell.
#include "engine/Claim.h"
#include "engine/Features.h"

using namespace MineVar;

// A single clue must force ALL its remaining cells to the same state.
// Never run a whole-board search here: deductions involving several clues
// remain for the players. Only the two global mine-count limits are automatic.
static std::string completions(MinesweeperBoard& board, const std::string& progress) {
    const int n = board.getSize();
    const int unknown = std::ranges::count(progress, '.');
    const int left = board.getTotalMines() - std::ranges::count(progress, 'f');
    if (left < 0 || left > unknown) throw std::logic_error("inconsistent mine count");
    std::string next(n*n, '.');
    if (left == 0 || left == unknown) {
        for (int i = 0; i < n*n; ++i)
            if (progress[i] == '.') next[i] = left == 0 ? 'o' : 'f';
        return next;
    }

    struct Scope {
        std::vector<int> cells;
        bool canMine = false, canSafe = false;
    };
    std::vector<Scope> scopes(n*n);
    ContradictionSolver(board).visitCandidateSupport(
        [&](int r, int c, int y, int x, int, bool sight, int mine, int safe) {
            if (sight) {
                // A sight ray stops at a flag. Revisit the next square only
                // after the first unknown on the ray is opened.
                const int dy = (r > y) - (r < y), dx = (c > x) - (c < x);
                for (int a = y+dy, b = x+dx; a != r || b != c; a += dy, b += dx)
                    if (progress[a*n+b] != 'o') return;
            }
            if (!mine && !safe) throw std::logic_error("inconsistent clue");
            auto& scope = scopes[y*n+x];
            scope.cells.push_back(r*n+c);
            scope.canMine |= mine != 0;
            scope.canSafe |= safe != 0;
        });
    for (const auto& scope : scopes) {
        if (scope.canMine == scope.canSafe) continue;
        char state = scope.canMine ? 'f' : 'o';
        for (int i : scope.cells) {
            if (next[i] != '.' && next[i] != state) throw std::logic_error("conflicting clues");
            next[i] = state;
        }
    }
    return next;
}

int main(int argc, char** argv) try {
    if (argc == 2 && std::string_view(argv[1]) == "--features") {
        std::cout << policyKind;
        for (auto name : featureNames) std::cout << ' ' << name;
        std::cout << '\n';
        return 0;
    }
    if (argc != 1) throw std::invalid_argument("unexpected argument");
    Record rec{};
    std::string progress, action;
    if (!(std::cin >> rec.rule >> rec.cols >> rec.mines >> rec.cells >> progress >> action))
        throw std::invalid_argument("incomplete request");
    const int n = rec.rows = rec.cols;
    if (n < 5 || n > 8 || progress.size() != size_t(n*n) || rec.rule.size() > 8)
        throw std::invalid_argument("bad size or rule");
    auto mode = modeFromLabel(rec.rule);
    auto board = makeBoard(rec,mode);
    for (int i = 0; i < n*n; ++i) {
        int r = i/n, c = i%n;
        if (board.getIsGiven(r,c)) progress[i] = 'o';
        if (progress[i] == 'o') reveal(rec,i,mode,board);
        else if (progress[i] == 'f' && rec.cells[i] == 'f') board.setCell(r,c,MINE);
        else if (progress[i] != '.') throw std::invalid_argument("invalid progress");
    }
    // Verify that the current premises are satisfiable before testing a claim.
    // Keep the witness separate from the position passed to counterexample().
    auto known = board;
    for (int i = 0; i < n*n; ++i)
        if (progress[i] == '.') known.setCell(i/n,i%n,rec.cells[i] == 'f' ? MINE : SAFE_UNKNOWN);
    if (!ContradictionSolver(known).hasSolution()) throw std::invalid_argument("inconsistent position");

    std::string status = "board", layout = "-";
    int target = -1;
    if (action == "safe" || action == "mine" || action == "batch") {
        // Keep the single-kind proof interface for offline model evaluation.
        // Chat batches allow both kinds and resolve completed clues afterwards.
        std::vector<std::pair<int,char>> claims;
        std::string requested(n*n, '.');
        for (std::string token; std::cin >> token;) {
            char kind = action == "batch" ? token[0] : (action == "mine" ? 'f' : 'o');
            if (action == "batch") token.erase(0, 1);
            if ((kind != 'o' && kind != 'f') || token.empty() || token.size() > 2 ||
                token.find_first_not_of("0123456789") != std::string::npos)
                throw std::invalid_argument("bad claim");
            int i = std::stoi(token);
            if (i >= n*n || progress[i] != '.' || requested[i] != '.')
                throw std::invalid_argument("bad target");
            requested[i] = kind;
            claims.emplace_back(i, kind);
        }
        if (claims.empty()) throw std::invalid_argument("missing claims");
        status = "accepted";
        // Never use a new clue or another claim to justify this batch.
        for (auto [i, kind] : claims) {
            if (auto witness = counterexample(board,i,kind == 'f')) {
                status = "counterexample";
                target = i;
                layout = *witness;
                break;
            }
        }
        if (status == "accepted") {
            do {
                for (int i = 0; i < n*n; ++i) {
                    if (requested[i] == '.') continue;
                    bool mine = requested[i] == 'f';
                    if (progress[i] != '.' || mine != (rec.cells[i] == 'f'))
                        throw std::logic_error("proof disagrees with known solution");
                    progress[i] = requested[i];
                    if (mine) board.setCell(i/n,i%n,MINE);
                    else reveal(rec,i,mode,board);
                }
                if (action != "batch") break;
                requested = completions(board, progress);
            } while (requested.find_first_not_of('.') != std::string::npos);
        }
    } else if (action == "hint") {
        auto copy = board;
        ContradictionSolver solver(copy);
        RuleWeights weights{};
        for (double& weight : weights)
            if (!(std::cin >> weight) || !std::isfinite(weight) || std::abs(weight) > 1e6)
                throw std::invalid_argument("missing or invalid hint model");
        std::vector<double> scores(n*n);
        forEachFeature(copy,solver,[&](int i, const auto& f) { scores[i] = logit(weights,f); });
        auto moves = solver.findForcedMoves(true,scores);
        if (!moves.consistent) throw std::logic_error("inconsistent hint");
        bool mine = moves.safeCells.empty();
        status = "none";
        if (!mine || !moves.mines.empty()) {
            auto [r,c] = (mine ? moves.mines : moves.safeCells).front();
            target = r*n+c;
            if (mine != (rec.cells[target] == 'f') || counterexample(board,target,mine))
                throw std::logic_error("unproven hint");
            status = mine ? "mine" : "safe";
        }
    } else if (action != "show") throw std::invalid_argument("bad action");

    std::cout << status << ' ' << target << ' ' << layout << ' ' << progress << '\n';
    for (int i = 0; i < n*n; ++i) {
        int r = i/n, c = i%n;
        if (progress[i] != 'o') std::cout << progress[i];
        else if (board.getCell(r,c) == SAFE_UNKNOWN) std::cout << '?';
        else {
            std::cout << board.getClueText(r,c);
            if (mode.perClueRules) {
                std::cout << ':' << getRuleLabel(board.getRule(r,c));
                if (int extra = board.getAdditionalClueRule(r,c); extra >= 0)
                    std::cout << getRuleLabel(extra);
            }
        }
        std::cout << (c+1 == n ? '\n' : ' ');
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << "minevar_judge: " << e.what() << '\n';
    return 1;
}
