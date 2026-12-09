#pragma once

#include <atomic>
#include <chrono>
#include <vector>

#include "nnue.h"
#include "tt.h"

// Hand-set search constants, gathered here so they can be tuned automatically (SPSA). The defaults are the
// values the engine was tested with; only a -DTRIDENT_TUNE build exposes them, as T_* UCI options.
struct TuneParams {
  int asp_delta = 18;          // initial aspiration window (cp)
  int rfp_margin = 80;         // reverse futility pruning margin per ply
  int nmp_eval_div = 200;      // null-move reduction grows by 1 per this many cp of eval above beta (max 3)
  int probcut_margin = 200;    // ProbCut: beta + margin - improving_bonus * improving
  int probcut_improving = 60;
  int lmp_base = 3;            // late move pruning: quiets tried >= (lmp_base + depth^2) / (improving ? 1 : 2)
  int fut_base = 100;          // futility pruning: static eval + fut_base + fut_mult * depth <= alpha
  int fut_mult = 100;
  int hist_prune = 4000;       // history pruning: history < -hist_prune * depth
  int see_quiet = 50;          // SEE pruning of quiet moves below -see_quiet * depth
  int see_capture = 25;        // SEE pruning of captures below -see_capture * depth^2
  int lmr_base = 75;           // LMR table: lmr_base / 100 + ln(depth) * ln(moves) / (lmr_div / 100)
  int lmr_div = 225;
  int lmr_hist_div = 8192;     // LMR: reduction -= history / lmr_hist_div
  int hist_bonus_mult = 16;    // history bonus: min(mult * depth^2 + lin * depth, max)
  int hist_bonus_lin = 32;
  int hist_bonus_max = 1800;
  int singular_x10 = 10;       // singular extension: beta = tt score - depth * singular_x10 / 10
  int qs_fut_margin = 200;     // quiescence delta pruning margin
};
extern TuneParams tune;
void init_lmr();  // rebuilds the LMR table after lmr_base or lmr_div change

struct Limits {
  int depth = MAX_PLY - 1;
  u64 nodes = 0;
  u64 soft_nodes = 0;
  i64 soft_ms = 0;
  i64 hard_ms = 0;
  bool uci_limit_strength = false;
  int uci_elo = 1500;
  int skill_level = 20;
  int nmp_min_material = 0;  // skip null move when the side to move has less non-pawn material
  int lmr_scale = 100;       // percent applied to the late-move reduction
  bool check_extension = false;  // off since the Gen 5 SPRT (+33.1 Elo with TtPvSign=-1)
  int check_extension_mode = 0;  // 0 = extend every check, 1 = extend only SEE-safe checks
  int tt_pv_sign = -1;           // LMR adjustment at TT-PV nodes (+1 = reduce more, -1 = reduce less)
  bool low_material_guard = false;  // skip move-loop pruning when the mover has only pawns and king
  int correction_mode = 0;          // 0 = pawn-structure correction only, 1 = also non-pawn-piece correction
  bool threat_history = false;      // index quiet history by whether the from/to squares are attacked
  int contempt = 0;                 // centipawns by which the root side dislikes a repetition/50-move draw
                                    // (positive = play on for a win instead of shuffling; 0 = draw is 0)
  std::vector<Move> root_moves;  // if not empty, only these root moves are searched (gambit mode)
};

struct SearchResult {
  Move best = NO_MOVE;
  int score = 0;
  int depth = 0;
  u64 nodes = 0;
};

class Searcher {
 public:
  Searcher(TT& tt, std::atomic<bool>& stop);
  SearchResult go(const Position& root, const Limits& limits);
  void clear();
  void set_network(const nnue::Network* net) { net_ = net; }
  int static_eval(const Position& pos);
  u64 node_count() const { return nodes_.load(std::memory_order_relaxed); }

  std::vector<u64> game_keys;
  bool print_info = true;
  int thread_id = 0;
  std::vector<const Searcher*> peers;

 private:
  struct Frame {
    Move move = NO_MOVE;
    int piece = NO_PIECE;
    int static_eval = NO_SCORE;
    Move excluded = NO_MOVE;
    Move killers[2] = {NO_MOVE, NO_MOVE};
    bool extend_check = false;
  };

  int search(const Position& pos, int alpha, int beta, int depth, int ply, bool cutnode);
  int qsearch(const Position& pos, int alpha, int beta, int ply);
  int evaluate(const Position& pos, int ply);
  int evaluate_with_noise(const Position& pos, int ply);
  int max_depth_limit() const;
  Move pick_move_for_skill(const MoveList& list, const int* scores, Move best_move) const;
  int corrected(const Position& pos, int raw) const;
  void update_correction(const Position& pos, int depth, int diff);
  int quiet_history(const Position& pos, Move m, int ply) const;
  int threat_flags(const Position& pos, Move m) const;
  void update_quiet(const Position& pos, Move m, int ply, int bonus);
  int& capture_history(const Position& pos, Move m);
  int capture_history(const Position& pos, Move m) const;
  void score_moves(const Position& pos, const MoveList& list, int* scores, Move tt_move, int ply) const;
  bool repeated(const Position& pos, int ply) const;
  bool should_stop();
  i64 elapsed_ms() const;
  void report(int depth, int score) const;
  Frame& frame(int ply) { return stack_[ply + 2]; }
  const Frame& frame(int ply) const { return stack_[ply + 2]; }
  void count_node() { nodes_.store(nodes_.load(std::memory_order_relaxed) + 1, std::memory_order_relaxed); }

  static constexpr int CORRECTION_SIZE = 16384;
  static constexpr int CORRECTION_GRAIN = 256;
  static constexpr int PAWN_HISTORY_SIZE = 8192;

  TT& tt_;
  std::atomic<bool>& stop_;
  std::atomic<u64> nodes_{0};
  const nnue::Network* net_ = nullptr;
  Limits limits_;
  std::chrono::steady_clock::time_point start_;
  bool stopped_ = false;
  int seldepth_ = 0;
  int root_depth_ = 0;
  int contempt_ = 0;   // centipawns the root side dislikes a repetition/50-move draw (see Limits::contempt)
  int root_stm_ = 0;   // side to move at the root, so the draw score has the right sign at every node
  int history_[2][64][64];
  int threat_history_[2][64][64][4];  // [side][from][to][from_attacked | to_attacked << 1]
  std::vector<int> continuation_;
  std::vector<i16> pawn_history_;
  int capture_history_[12][64][6];
  int correction_[2][CORRECTION_SIZE];
  int nonpawn_corr_[2][2][CORRECTION_SIZE];  // [side to move][piece colour][non-pawn key]
  Frame stack_[MAX_PLY + 8];
  u64 keys_[MAX_PLY + 8];
  Move pv_[MAX_PLY + 1][MAX_PLY + 1];
  int pv_len_[MAX_PLY + 1];
  std::vector<nnue::Accumulator> acc_;
  nnue::RefreshCache cache_;
};
