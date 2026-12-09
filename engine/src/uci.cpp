#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "book.h"
#include "datagen.h"
#include "search.h"

namespace {

constexpr const char* ENGINE_NAME = "Trident 5";

#if defined(TRIDENT_TUNE)
// Search constants exposed for SPSA tuning (tune build only). Defaults are the current values in TuneParams.
struct TuneOption {
  const char* name;
  int* value;
  int min, max;
};
const TuneOption TUNE_OPTIONS[] = {
    {"T_AspDelta", &tune.asp_delta, 5, 60},
    {"T_RfpMargin", &tune.rfp_margin, 30, 200},
    {"T_NmpEvalDiv", &tune.nmp_eval_div, 50, 600},
    {"T_ProbCutMargin", &tune.probcut_margin, 50, 400},
    {"T_ProbCutImproving", &tune.probcut_improving, 0, 150},
    {"T_LmpBase", &tune.lmp_base, 1, 10},
    {"T_FutBase", &tune.fut_base, 0, 300},
    {"T_FutMult", &tune.fut_mult, 30, 250},
    {"T_HistPrune", &tune.hist_prune, 1000, 12000},
    {"T_SeeQuiet", &tune.see_quiet, 10, 150},
    {"T_SeeCapture", &tune.see_capture, 5, 80},
    {"T_LmrBase", &tune.lmr_base, 0, 200},
    {"T_LmrDiv", &tune.lmr_div, 120, 400},
    {"T_LmrHistDiv", &tune.lmr_hist_div, 2000, 20000},
    {"T_HistBonusMult", &tune.hist_bonus_mult, 4, 40},
    {"T_HistBonusLin", &tune.hist_bonus_lin, 0, 100},
    {"T_HistBonusMax", &tune.hist_bonus_max, 500, 4000},
    {"T_SingularX10", &tune.singular_x10, 3, 30},
    {"T_QsFutMargin", &tune.qs_fut_margin, 50, 400},
};
#endif

struct Engine {
  TT tt;
  std::atomic<bool> stop{false};
  std::vector<std::unique_ptr<Searcher>> threads;
  Searcher* searcher = nullptr;
  std::thread worker;
  nnue::Network net;
  bool use_net = false;
  std::string default_net;  // network found next to the binary at startup ("" if none)
  Position pos = Position::startpos();
  std::vector<u64> history;
  int move_overhead = 30;
  bool uci_limit_strength = false;
  int uci_elo = 1500;
  int skill_level = 20;
  int nmp_min_material = 0;
  int lmr_scale = 100;
  bool check_extension = false;  // off since the Gen 5 SPRT (+33.1 Elo with TtPvSign=-1)
  int check_extension_mode = 0;
  int tt_pv_sign = -1;
  bool low_material_guard = false;
  bool threat_history = false;
  int correction_mode = 0;
  int contempt = 0;
  int gpu_device = 0;
  gambit::Settings gambit;
  std::atomic<bool> stop_requested{false};  // a GUI stop, which gambit mode must not re-arm past
  std::atomic<bool> input_closed{false};
  bool unbounded_search = false;  // current search is "go infinite"

  Engine() {
    tt.resize(64);
    set_threads(1);
  }
  void set_threads(int n) {
    threads.clear();
    for (int i = 0; i < n; i++) {
      threads.push_back(std::make_unique<Searcher>(tt, stop));
      threads.back()->thread_id = i;
      threads.back()->print_info = i == 0;
    }
    searcher = threads[0].get();
    for (int i = 1; i < n; i++) searcher->peers.push_back(threads[i].get());
  }
  void wait() {
    if (worker.joinable()) worker.join();
  }
  void halt() {
    stop_requested = true;
    stop = true;
    wait();
    stop = false;
    stop_requested = false;
  }
};

u64 perft(const Position& pos, int depth) {
  MoveList list;
  pos.gen_moves(list, false);
  u64 nodes = 0;
  Position next;
  for (int i = 0; i < list.size; i++) {
    if (!pos.make(list.moves[i], next)) continue;
    nodes += depth <= 1 ? 1 : perft(next, depth - 1);
  }
  return nodes;
}

void cmd_perft(const Position& pos, int depth) {
  const auto start = std::chrono::steady_clock::now();
  MoveList list;
  pos.gen_moves(list, false);
  u64 total = 0;
  Position next;
  for (int i = 0; i < list.size; i++) {
    if (!pos.make(list.moves[i], next)) continue;
    const u64 n = depth <= 1 ? 1 : perft(next, depth - 1);
    std::printf("%s: %llu\n", move_to_uci(list.moves[i]).c_str(), (unsigned long long)n);
    total += n;
  }
  const double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  std::printf("\nnodes %llu  time %.2fs  (%.1f Mnps)\n", (unsigned long long)total, secs, total / std::max(secs, 1e-9) / 1e6);
}

bool cmd_perftsuite(bool deep) {
  struct Case {
    const char* fen;
    int depth, deep_depth;
    u64 nodes, deep_nodes;
  };
  const Case cases[] = {
      {"rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 5, 6, 4865609, 119060324},
      {"r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 4, 5, 4085603, 193690690},
      {"8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 5, 6, 674624, 11030083},
      {"r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 4, 5, 422333, 15833292},
      {"rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 4, 5, 2103487, 89941194},
      {"r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", 4, 5, 3894594, 164075551},
  };
  bool ok = true;
  for (const Case& c : cases) {
    Position pos;
    pos.set_fen(c.fen);
    const int depth = deep ? c.deep_depth : c.depth;
    const u64 expected = deep ? c.deep_nodes : c.nodes;
    const auto start = std::chrono::steady_clock::now();
    const u64 got = perft(pos, depth);
    const double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
    const bool pass = got == expected;
    ok &= pass;
    std::printf("%s  depth %d  %llu (expected %llu)  %.2fs  %s\n", pass ? "PASS" : "FAIL", depth, (unsigned long long)got,
                (unsigned long long)expected, secs, c.fen);
    std::fflush(stdout);
  }
  std::printf("perft suite: %s\n", ok ? "all passed" : "FAILURES");
  return ok;
}

void cmd_nnuecheck(Engine& e, int games) {
  if (!e.use_net) {
    std::printf("nnuecheck: load a network first (setoption name EvalFile value <file>)\n");
    return;
  }
  // Plays random games. After every move the incrementally updated accumulator (king-state changes go through the
  // refresh cache) must equal a full recomputation, and the SIMD output must equal the scalar one in every output
  // bucket. At every ply all legal king moves, castlings, en passant captures and promotions are checked as well,
  // which also exercises the cache with sibling positions the way the search does.
  const nnue::Network& net = e.net;
  const int h = net.hidden;
  auto acc = std::make_unique<nnue::Accumulator[]>(4);
  auto cache = std::make_unique<nnue::RefreshCache>();
  cache->attach(net);
  Rng rng(2026);
  u64 checked = 0, mismatches = 0, flags[4] = {0, 0, 0, 0}, king_moves = 0, bucket_changes = 0, mirror_flips = 0;
  auto same_acc = [h](const nnue::Accumulator& a, const nnue::Accumulator& b) {
    bool same = a.state[0] == b.state[0] && a.state[1] == b.state[1];
    for (int p = 0; p < 2 && same; p++)
      for (int i = 0; i < h && same; i++) same = a.v[p][i] == b.v[p][i];
    return same;
  };
  auto check = [&](const Position& pos, Move m, const Position& next, nnue::Accumulator& out) {
    nnue::update(net, out, acc[0], pos, next, cache.get());
    nnue::refresh(net, acc[2], next);
    const int bucket = nnue::output_bucket(net, next);
    const int fast = nnue::evaluate(net, out, next.stm, bucket);
    bool same = same_acc(out, acc[2]) && fast == nnue::evaluate(net, acc[2], next.stm, bucket) &&
                fast == nnue::evaluate_scalar(net, acc[2], next.stm, bucket);
    for (int b = 0; b < net.output_buckets && same; b++)
      same = nnue::evaluate(net, out, next.stm, b) == nnue::evaluate_scalar(net, out, next.stm, b);
    checked++;
    flags[move_flag(m)]++;
    king_moves += type_of(pos.board[move_from(m)]) == KING;
    for (int p = 0; p < 2; p++) {
      bucket_changes += (acc[0].state[p] >> 1) != (out.state[p] >> 1);
      mirror_flips += ((acc[0].state[p] ^ out.state[p]) & 1) != 0;
    }
    mismatches += !same;
  };
  for (int g = 0; g < games; g++) {
    Position pos = Position::startpos();
    nnue::refresh(net, acc[0], pos, *cache);
    nnue::refresh(net, acc[2], pos);
    mismatches += !same_acc(acc[0], acc[2]);
    for (int ply = 0; ply < 400; ply++) {
      MoveList list;
      pos.gen_moves(list, false);
      Move legal[MAX_MOVES];
      int n = 0;
      Position next;
      for (int i = 0; i < list.size; i++)
        if (pos.make(list.moves[i], next)) legal[n++] = list.moves[i];
      if (n == 0 || pos.halfmove >= 100) break;
      const Move m = legal[rng.below(u32(n))];
      for (int i = 0; i < n; i++) {
        const Move x = legal[i];
        if (x == m || (type_of(pos.board[move_from(x)]) != KING && move_flag(x) == MF_NORMAL)) continue;
        pos.make(x, next);
        check(pos, x, next, acc[3]);
      }
      pos.make(m, next);
      check(pos, m, next, acc[1]);
      std::swap(acc[0], acc[1]);
      pos = next;
    }
  }
  std::printf("nnuecheck: network %s\n", net.describe().c_str());
  std::printf("nnuecheck: %llu moves checked (normal %llu, promotion %llu, en passant %llu, castling %llu; "
              "king moves %llu, king bucket changes %llu, mirror flips %llu): %s\n",
              (unsigned long long)checked, (unsigned long long)flags[0], (unsigned long long)flags[1],
              (unsigned long long)flags[2], (unsigned long long)flags[3], (unsigned long long)king_moves,
              (unsigned long long)bucket_changes, (unsigned long long)mirror_flips,
              mismatches ? (std::to_string(mismatches) + " MISMATCHES").c_str() : "all match");
  std::fflush(stdout);
}

void cmd_bench(Engine& e, int depth) {
  const char* fens[] = {
      "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
      "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
      "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
      "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
      "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
      "r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R2QK2R w KQ - 0 8",
      "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
      "8/8/8/4k3/8/8/3QK3/8 w - - 0 1",
      "2r3k1/pp3ppp/4p3/3pP3/3P4/P1R2N2/1q3PPP/3Q2K1 b - - 0 1",
  };
  u64 total = 0;
  const auto start = std::chrono::steady_clock::now();
  e.searcher->set_network(e.use_net ? &e.net : nullptr);
  e.searcher->print_info = false;
  for (const char* fen : fens) {
    Position pos;
    pos.set_fen(fen);
    e.tt.clear();
    e.searcher->clear();
    e.searcher->game_keys.clear();
    Limits limits;
    limits.depth = depth;
    limits.nmp_min_material = e.nmp_min_material;
    limits.lmr_scale = e.lmr_scale;
    limits.check_extension = e.check_extension;
    limits.check_extension_mode = e.check_extension_mode;
    limits.tt_pv_sign = e.tt_pv_sign;
    limits.low_material_guard = e.low_material_guard;
    limits.threat_history = e.threat_history;
    limits.correction_mode = e.correction_mode;
    limits.contempt = e.contempt;
    const SearchResult r = e.searcher->go(pos, limits);
    total += r.nodes;
    std::printf("bench: %-8s %+6d  %10llu nodes  %s\n", move_to_uci(r.best).c_str(), r.score, (unsigned long long)r.nodes, fen);
  }
  e.searcher->print_info = true;
  const double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  std::printf("Bench: %llu nodes %.0f nps\n", (unsigned long long)total, total / std::max(secs, 1e-9));
  std::fflush(stdout);
}

void print_board(Engine& e) {
  std::string out = "\n +---+---+---+---+---+---+---+---+\n";
  for (int r = 7; r >= 0; r--) {
    for (int f = 0; f < 8; f++) {
      const int p = e.pos.board[make_sq(f, r)];
      out += std::string(" | ") + (p == NO_PIECE ? ' ' : "PNBRQKpnbrqk"[p]);
    }
    out += " | " + std::to_string(r + 1) + "\n +---+---+---+---+---+---+---+---+\n";
  }
  out += "   a   b   c   d   e   f   g   h\n\nFen: " + e.pos.fen() + "\n";
  std::printf("%s", out.c_str());
  std::fflush(stdout);
}

void cmd_eval(Engine& e) {
  e.searcher->set_network(e.use_net ? &e.net : nullptr);
  const int v = e.searcher->static_eval(e.pos);
  std::printf("eval: %d cp (side to move), %d cp (white), using %s\n", v, e.pos.stm == WHITE ? v : -v,
              e.use_net ? e.net.path.c_str() : "material");
  std::fflush(stdout);
}

void cmd_position(Engine& e, std::istringstream& in) {
  std::string token;
  in >> token;
  Position pos;
  if (token == "startpos") {
    pos = Position::startpos();
    in >> token;
  } else if (token == "fen") {
    std::string fen, part;
    while (in >> part && part != "moves") fen += part + " ";
    if (!pos.set_fen(fen)) {
      std::printf("info string invalid fen\n");
      return;
    }
    token = part;
  } else {
    return;
  }
  std::vector<u64> keys;
  if (token == "moves") {
    std::string text;
    while (in >> text) {
      const Move m = parse_uci_move(pos, text);
      if (m == NO_MOVE) {
        std::printf("info string illegal move %s\n", text.c_str());
        break;
      }
      keys.push_back(pos.key);
      Position next;
      pos.make(m, next);
      pos = next;
    }
  }
  e.pos = pos;
  e.history = keys;
}

void cmd_go(Engine& e, std::istringstream& in) {
  e.halt();
  e.stop = false;
  Limits limits;
  i64 wtime = -1, btime = -1, winc = 0, binc = 0, movetime = 0, movestogo = 0;
  bool infinite = false, depth_given = false, nodes_given = false;
  std::string token;
  while (in >> token) {
    if (token == "wtime") in >> wtime;
    else if (token == "btime") in >> btime;
    else if (token == "winc") in >> winc;
    else if (token == "binc") in >> binc;
    else if (token == "movestogo") in >> movestogo;
    else if (token == "movetime") in >> movetime;
    else if (token == "depth") depth_given = bool(in >> limits.depth);
    else if (token == "nodes") nodes_given = bool(in >> limits.nodes);
    else if (token == "infinite") infinite = true;
  }
  const i64 time_left = e.pos.stm == WHITE ? wtime : btime;
  const i64 inc = e.pos.stm == WHITE ? winc : binc;
  if (movetime > 0) {
    // movetime: search the full requested time (no early exit on a stable best move).
    limits.hard_ms = std::max<i64>(1, movetime - e.move_overhead);
  } else if (time_left >= 0 && !infinite) {
    const i64 available = std::max<i64>(1, time_left - e.move_overhead);
    const i64 moves_left = movestogo > 0 ? std::min<i64>(movestogo, 50) : 25;
    limits.hard_ms = std::max<i64>(1, available * 3 / 4);
    limits.soft_ms = std::clamp<i64>(available / moves_left + inc * 3 / 4, 1, limits.hard_ms);
    limits.hard_ms = std::min(limits.hard_ms, limits.soft_ms * 4);
  }
  // No fixed per-move caps (they limited longer time controls, see experiments/REPORT-e2tm.md).
  // A bare "go" with no limit at all keeps the old 3 s / 1.5 s default so it terminates.
  if (!infinite && movetime <= 0 && time_left < 0 && !depth_given && !nodes_given) {
    limits.hard_ms = 3000;
    limits.soft_ms = 1500;
  }
  e.unbounded_search = infinite;
  limits.depth = std::clamp(limits.depth, 1, MAX_PLY - 1);
  limits.uci_limit_strength = e.uci_limit_strength;
  limits.uci_elo = e.uci_elo;
  limits.skill_level = e.skill_level;
  limits.nmp_min_material = e.nmp_min_material;
  limits.lmr_scale = e.lmr_scale;
  limits.check_extension = e.check_extension;
  limits.check_extension_mode = e.check_extension_mode;
  limits.tt_pv_sign = e.tt_pv_sign;
  limits.low_material_guard = e.low_material_guard;
  limits.threat_history = e.threat_history;
  limits.correction_mode = e.correction_mode;
  limits.contempt = e.contempt;
  for (auto& t : e.threads) {
    t->game_keys = e.history;
    t->set_network(e.use_net ? &e.net : nullptr);
  }
  e.worker = std::thread([&e, limits, root = e.pos, infinite] {
    const auto run = [&e, &root](const Limits& l) {
      std::vector<std::thread> helpers;
      for (size_t i = 1; i < e.threads.size(); i++)
        helpers.emplace_back([&e, i, root, l] { e.threads[i]->go(root, l); });
      SearchResult r = e.searcher->go(root, l);
      e.stop = true;
      for (std::thread& h : helpers) h.join();
      for (size_t i = 1; i < e.threads.size(); i++) r.nodes += e.threads[i]->node_count();
      return r;
    };
    const auto resume = [&e] {
      e.stop = false;
      if (!e.stop_requested) return true;
      e.stop = true;
      return false;
    };
    const SearchResult r = e.gambit.enabled ? gambit::choose(e.gambit, root, limits, run, resume) : run(limits);
    // UCI: in infinite mode bestmove is sent only after "stop" (or quit / end of input). The
    // search itself set e.stop to wind down its helpers, so wait on the GUI stop flag instead.
    while (infinite && !e.stop_requested.load() && !e.input_closed.load())
      std::this_thread::sleep_for(std::chrono::milliseconds(1));
    e.stop = true;
    std::printf("bestmove %s\n", move_to_uci(r.best).c_str());
    std::fflush(stdout);
  });
}

void cmd_setoption(Engine& e, std::istringstream& in) {
  std::string token, name, value;
  in >> token;
  while (in >> token && token != "value") name += (name.empty() ? "" : " ") + token;
  while (in >> token) value += (value.empty() ? "" : " ") + token;
  e.halt();
#if defined(TRIDENT_TUNE)
  for (const TuneOption& t : TUNE_OPTIONS)
    if (name == t.name) {
      *t.value = std::clamp(std::stoi(value), t.min, t.max);
      if (t.value == &tune.lmr_base || t.value == &tune.lmr_div) init_lmr();
      std::printf("info string %s set to %d\n", t.name, *t.value);
      return;
    }
#endif
  if (name == "Hash") {
    e.tt.resize(size_t(std::clamp(std::stoi(value), 1, 65536)));
  } else if (name == "Threads") {
    e.set_threads(std::clamp(std::stoi(value), 1, 1024));
  } else if (name == "Move Overhead") {
    e.move_overhead = std::clamp(std::stoi(value), 0, 5000);
  } else if (name == "UCI_Chess960") {
    const bool on = value == "true" || value == "1";
    set_chess960(on);
    std::printf("info string UCI_Chess960 %s\n", on ? "true" : "false");
  } else if (name == "EvalFile") {
    // An empty value, "<none>" or "<default>" (what GUIs send back as the option's default) means the network
    // found next to the binary at startup. Only "material" switches the network off on purpose.
    const std::string file = (value.empty() || value == "<none>" || value == "<default>") ? e.default_net : value;
    if (file.empty() || file == "material") {
      e.use_net = false;
      std::printf("info string using material evaluation%s\n",
                  file == "material" ? "" : " (no network found next to the engine: set EvalFile)");
    } else {
      std::string error;
      e.use_net = e.net.load(file, error);
      std::printf("info string %s\n",
                  e.use_net ? ("loaded network " + file + " (" + e.net.describe() + ")").c_str() : error.c_str());
      if (!e.use_net && !e.default_net.empty() && file != e.default_net) {
        std::string fallback_error;
        e.use_net = e.net.load(e.default_net, fallback_error);
        if (e.use_net) std::printf("info string kept the default network %s\n", e.default_net.c_str());
      }
      if (!e.use_net) std::printf("info string WARNING: no network loaded, using material evaluation\n");
      if (e.use_net && nnue::gpu_enabled()) {
        std::string gpu_error;
        if (nnue::gpu_init(e.net, e.gpu_device, gpu_error))
          std::printf("info string GPU: %s\n", nnue::gpu_info().c_str());
        else {
          nnue::set_gpu(false);
          std::printf("info string GPU unavailable: %s\n", gpu_error.c_str());
        }
      }
    }
  } else if (name == "UCI_LimitStrength") {
    e.uci_limit_strength = (value == "true" || value == "1");
    std::printf("info string UCI_LimitStrength set to %s\n", e.uci_limit_strength ? "true" : "false");
  } else if (name == "UCI_Elo") {
    e.uci_elo = std::clamp(std::stoi(value), 1320, 3190);
    std::printf("info string UCI_Elo set to %d\n", e.uci_elo);
  } else if (name == "Skill Level") {
    e.skill_level = std::clamp(std::stoi(value), 0, 20);
    std::printf("info string Skill Level set to %d\n", e.skill_level);
  } else if (name == "NMPMinMaterial") {
    e.nmp_min_material = std::clamp(std::stoi(value), 0, 4000);
    std::printf("info string NMPMinMaterial set to %d\n", e.nmp_min_material);
  } else if (name == "LMRScale") {
    e.lmr_scale = std::clamp(std::stoi(value), 50, 200);
    std::printf("info string LMRScale set to %d\n", e.lmr_scale);
  } else if (name == "CheckExtension") {
    e.check_extension = (value == "true" || value == "1");
    std::printf("info string CheckExtension set to %s\n", e.check_extension ? "true" : "false");
  } else if (name == "CheckExtensionMode") {
    e.check_extension_mode = std::clamp(std::stoi(value), 0, 1);
    std::printf("info string CheckExtensionMode set to %d\n", e.check_extension_mode);
  } else if (name == "TtPvSign") {
    e.tt_pv_sign = std::clamp(std::stoi(value), -1, 1);
    std::printf("info string TtPvSign set to %d\n", e.tt_pv_sign);
  } else if (name == "LowMaterialGuard") {
    e.low_material_guard = (value == "true" || value == "1");
    std::printf("info string LowMaterialGuard set to %s\n", e.low_material_guard ? "true" : "false");
  } else if (name == "ThreatHistory") {
    e.threat_history = (value == "true" || value == "1");
    std::printf("info string ThreatHistory set to %s\n", e.threat_history ? "true" : "false");
  } else if (name == "CorrectionMode") {
    e.correction_mode = std::clamp(std::stoi(value), 0, 1);
    std::printf("info string CorrectionMode set to %d\n", e.correction_mode);
  } else if (name == "Contempt") {
    e.contempt = std::clamp(std::stoi(value), -100, 100);
    std::printf("info string Contempt set to %d\n", e.contempt);
  } else if (gambit::set_option(e.gambit, name, value)) {
    // GambitBook, Gambits, GambitMargin, GambitVariety (book.cpp)
#if defined(TRIDENT_OPENCL)
  } else if (name == "UseGPU") {
    const bool on = value == "true" || value == "1";
    nnue::set_gpu(on);
    if (on) {
      if (!e.use_net) {
        nnue::set_gpu(false);
        std::printf("info string GPU: load a network first\n");
      } else {
        std::string error;
        if (nnue::gpu_init(e.net, e.gpu_device, error)) {
          std::printf("info string GPU: %s\n", nnue::gpu_info().c_str());
        } else {
          nnue::set_gpu(false);
          std::printf("info string GPU unavailable: %s\n", error.c_str());
        }
      }
    } else {
      nnue::gpu_shutdown();
      std::printf("info string GPU disabled: using the CPU\n");
    }
  } else if (name == "GPUDevice") {
    e.gpu_device = std::clamp(std::stoi(value), 0, 15);
    if (e.use_net && nnue::gpu_enabled()) {
      std::string error;
      if (nnue::gpu_init(e.net, e.gpu_device, error))
        std::printf("info string GPU: %s\n", nnue::gpu_info().c_str());
      else {
        nnue::set_gpu(false);
        std::printf("info string GPU unavailable: %s\n", error.c_str());
      }
    }
#endif
  }
  std::fflush(stdout);
}

bool handle(Engine& e, const std::string& line) {
  std::istringstream in(line);
  std::string cmd;
  in >> cmd;
  std::string rest;
  std::getline(in, rest);
  std::istringstream args(rest);
  if (cmd == "uci") {
    std::printf("id name %s\nid author markthegamer108\n", ENGINE_NAME);
    std::printf("option name Hash type spin default 64 min 1 max 65536\n");
    std::printf("option name Threads type spin default 1 min 1 max 1024\n");
    std::printf("option name Move Overhead type spin default 30 min 0 max 5000\n");
    std::printf("option name UCI_Chess960 type check default false\n");
    std::printf("option name EvalFile type string default <default>\n");
    std::printf("option name UCI_LimitStrength type check default false\n");
    std::printf("option name UCI_Elo type spin default 1500 min 1320 max 3190\n");
    std::printf("option name Skill Level type spin default 20 min 0 max 20\n");
    std::printf("option name NMPMinMaterial type spin default 0 min 0 max 4000\n");
    std::printf("option name LMRScale type spin default 100 min 50 max 200\n");
    std::printf("option name CheckExtension type check default false\n");
    std::printf("option name CheckExtensionMode type spin default 0 min 0 max 1\n");
    std::printf("option name TtPvSign type spin default -1 min -1 max 1\n");
    std::printf("option name LowMaterialGuard type check default false\n");
    std::printf("option name ThreatHistory type check default false\n");
    std::printf("option name CorrectionMode type spin default 0 min 0 max 1\n");
    std::printf("option name Contempt type spin default 0 min -100 max 100\n");
#if defined(TRIDENT_TUNE)
    for (const TuneOption& t : TUNE_OPTIONS)
      std::printf("option name %s type spin default %d min %d max %d\n", t.name, *t.value, t.min, t.max);
#endif
    gambit::print_uci_options();
#if defined(TRIDENT_OPENCL)
    std::printf("option name UseGPU type check default false\n");
    std::printf("option name GPUDevice type spin default 0 min 0 max 15\n");
#endif
    std::printf("uciok\n");
    if (e.use_net)
      std::printf("info string network %s (%s)\n", e.net.path.c_str(), e.net.describe().c_str());
    else
      std::printf("info string WARNING: no network loaded, using material evaluation (set EvalFile)\n");
  } else if (cmd == "isready") {
    std::printf("readyok\n");
  } else if (cmd == "ucinewgame") {
    e.halt();
    e.tt.clear();
    for (auto& t : e.threads) t->clear();
  } else if (cmd == "position") {
    e.halt();
    cmd_position(e, args);
  } else if (cmd == "go") {
    cmd_go(e, args);
  } else if (cmd == "stop") {
    e.halt();
  } else if (cmd == "setoption") {
    cmd_setoption(e, args);
  } else if (cmd == "quit") {
    e.halt();
    return false;
  } else if (cmd == "d") {
    print_board(e);
  } else if (cmd == "eval") {
    cmd_eval(e);
  } else if (cmd == "perft") {
    int depth = 1;
    args >> depth;
    cmd_perft(e.pos, depth);
  } else if (cmd == "perftsuite") {
    std::string mode;
    args >> mode;
    cmd_perftsuite(mode == "deep");
  } else if (cmd == "bench") {
    int depth = 10;
    args >> depth;
    e.halt();
    cmd_bench(e, depth);
  } else if (cmd == "nnuecheck") {
    int games = 200;
    args >> games;
    cmd_nnuecheck(e, games);
  } else if (cmd == "datagen") {
    e.halt();
    run_datagen(rest);
  } else if (cmd == "match") {
    e.halt();
    run_match(rest);
  } else if (cmd == "packfens") {
    e.halt();
    run_packfens(rest);
  } else if (cmd == "backend") {
    std::printf("info string backend %s\n", nnue::gpu_enabled() && nnue::gpu_ready()
                    ? ("gpu " + nnue::gpu_info()).c_str() : "cpu");
    std::fflush(stdout);
  } else if (!cmd.empty()) {
    std::printf("info string unknown command %s\n", cmd.c_str());
  }
  std::fflush(stdout);
  return true;
}

// Networks the engine tries when no EvalFile is set, in order: $TRIDENT_EVALFILE, then current.nnue,
// trident.nnue, trident-g5.nnue and trident-g4.nnue next to the binary, in ./nets and in ../nets.
std::vector<std::string> default_net_candidates(const char* argv0) {
  namespace fs = std::filesystem;
  std::vector<std::string> out;
  if (const char* env = std::getenv("TRIDENT_EVALFILE"); env && *env) out.emplace_back(env);
  std::error_code ec;
  fs::path exe;
#if defined(__linux__)
  exe = fs::read_symlink("/proc/self/exe", ec);
#endif
  if (exe.empty() && argv0 && *argv0) exe = fs::absolute(argv0, ec);
  if (exe.empty()) return out;
  const fs::path dir = exe.parent_path();
  for (const fs::path& base : {dir, dir / "nets", dir.parent_path() / "nets"})
    for (const char* name : {"current.nnue", "trident.nnue", "trident-g5.nnue", "trident-g4.nnue"})
      if (fs::is_regular_file(base / name, ec)) out.push_back((base / name).string());
  return out;
}

// Loads the first candidate that is a valid network (a checkout without symlink support turns
// current.nnue into a small text file, so a candidate that fails to load is skipped).
void load_default_net(Engine& e, const char* argv0) {
  for (const std::string& path : default_net_candidates(argv0)) {
    std::string error;
    if (e.net.load(path, error)) {
      e.use_net = true;
      e.default_net = path;
      return;
    }
  }
}

}

int main(int argc, char** argv) {
  init_bitboards();
  init_zobrist();
  Engine engine;
  load_default_net(engine, argc > 0 ? argv[0] : nullptr);
  if (argc > 1) {
    std::string line;
    for (int i = 1; i < argc; i++) line += std::string(i > 1 ? " " : "") + argv[i];
    if (line.rfind("perftsuite", 0) == 0) return cmd_perftsuite(line.find("deep") != std::string::npos) ? 0 : 1;
    handle(engine, line);
    engine.halt();
    nnue::gpu_shutdown();
    return 0;
  }
  std::string line;
  while (std::getline(std::cin, line))
    if (!handle(engine, line)) return engine.halt(), nnue::gpu_shutdown(), 0;
  engine.input_closed = true;
  if (engine.unbounded_search) engine.halt();  // "go infinite" never ends on its own
  else engine.wait();
  nnue::gpu_shutdown();
  return 0;
}
