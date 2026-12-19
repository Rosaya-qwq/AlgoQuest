// One request per process. A timeout or nonzero exit is never a proof.
// stdin: rule size mines bank_tokens progress action [indices, or weights for hint]
// stdout: verdict index witness progress, then one token per visible cell.
#include "engine/Claim.h"
#include "engine/Features.h"

using namespace MineVar;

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
    if (action == "safe" || action == "mine") {
        bool mine = action == "mine";
        std::vector<int> claims;
        for (int i; std::cin >> i;) {
            if (i < 0 || i >= n*n || progress[i] != '.' || std::ranges::find(claims,i) != claims.end())
                throw std::invalid_argument("bad target");
            claims.push_back(i);
        }
        if (!std::cin.eof() || claims.empty()) throw std::invalid_argument("missing or invalid claims");
        status = "accepted";
        // A batch is atomic. Never use a new clue or another claim to justify this move.
        for (int i : claims) {
            if (auto witness = counterexample(board,i,mine)) {
                status = "counterexample";
                target = i;
                layout = *witness;
                break;
            }
            if (mine != (rec.cells[i] == 'f')) throw std::logic_error("proof disagrees with known solution");
        }
        if (status == "accepted") for (int i : claims) {
            progress[i] = mine ? 'f' : 'o';
            if (mine) board.setCell(i/n,i%n,MINE);
            else reveal(rec,i,mode,board);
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
