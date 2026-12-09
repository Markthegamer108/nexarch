#include "book.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>

namespace gambit {

namespace {

constexpr int NORMAL_SHARE = 60;    // % of the time/node budget for the engine's own search
constexpr int MIN_BOOK_SHARE = 25;  // a book search always gets at least this % of the soft time
constexpr int MAX_DEPTH_GAP = 2;    // book scores more plies shallower than the normal search are not used

bool legal_ep(const Position& pos) {
  if (pos.ep == NO_SQ) return false;
  MoveList list;
  pos.gen_moves(list, true);
  Position next;
  for (int i = 0; i < list.size; i++)
    if (move_flag(list.moves[i]) == MF_EP && pos.make(list.moves[i], next)) return true;
  return false;
}

std::string names_path(const std::string& path) {
  const size_t slash = path.find_last_of("/\\"), dot = path.find_last_of('.');
  if (dot == std::string::npos || (slash != std::string::npos && dot < slash)) return path + ".names";
  return path.substr(0, dot) + ".names";
}

bool next_line(std::istream& in, std::string& line) {
  while (std::getline(in, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (!line.empty() && line[0] != '#') return true;
  }
  return false;
}

std::string score_text(int score) {
  if (std::abs(score) < MATE_BOUND) return "cp " + std::to_string(score);
  const int moves = (MATE - std::abs(score) + 1) / 2;
  return "mate " + std::to_string(score > 0 ? moves : -moves);
}

void scale(i64& v, int percent) {
  if (v > 0) v = std::max<i64>(1, v * percent / 100);
}

void scale(u64& v, int percent) {
  if (v > 0) v = std::max<u64>(1, v * u64(percent) / 100);
}

struct Candidate {
  Move move;
  const BookMove* book;
  int score, depth;
};

// A named sacrifice or attacking line. The engine treats a book move with such a name as the
// "brilliant" option when GambitAggression gives it a selection bonus; the search score still
// decides whether it is sound enough to play.
bool brilliant_name(const std::string& name) {
  std::string lower;
  lower.reserve(name.size());
  for (const char c : name) lower += char(std::tolower(static_cast<unsigned char>(c)));
  for (const char* key : {"gambit", "sacrifice", "trap", "attack"})
    if (lower.find(key) != std::string::npos) return true;
  return false;
}

}  // namespace

std::string epd_key(const Position& pos) {
  const std::string fen = pos.fen();
  size_t cut = 0;
  for (int spaces = 0; cut < fen.size(); cut++)
    if (fen[cut] == ' ' && ++spaces == 3) break;
  return fen.substr(0, cut + 1) + (legal_ep(pos) ? square_name(pos.ep) : "-");
}

bool Book::load(const std::string& path, std::string& message) {
  positions_.clear();
  std::ifstream in(path);
  if (!in) {
    message = "gambit book: cannot read " + path;
    return false;
  }
  size_t moves = 0, skipped = 0, named = 0;
  std::string line;
  while (next_line(in, line)) {
    const size_t semi = line.find(';');
    Position pos;
    if (semi == std::string::npos || !pos.set_fen(line.substr(0, semi))) {
      skipped++;
      continue;
    }
    const std::string key = epd_key(pos);
    std::vector<BookMove>& list = positions_[key];
    std::istringstream rest(line.substr(semi + 1));
    std::string uci;
    long weight = 0;
    while (rest >> uci >> weight) {
      if (parse_uci_move(pos, uci) == NO_MOVE) {
        skipped++;
        continue;
      }
      const int w = int(std::clamp(weight, 1L, 1L << 24));
      const auto it = std::find_if(list.begin(), list.end(), [&](const BookMove& b) { return b.uci == uci; });
      if (it != list.end()) {
        it->weight += w;
      } else {
        list.push_back({uci, w, ""});
        moves++;
      }
    }
    if (list.empty()) positions_.erase(key);
  }
  const std::string npath = names_path(path);
  std::ifstream names(npath);
  while (npath != path && names && next_line(names, line)) {
    const size_t a = line.find(';'), b = a == std::string::npos ? a : line.find(';', a + 1);
    Position pos;
    if (b == std::string::npos || !pos.set_fen(line.substr(0, a))) continue;
    const auto it = positions_.find(epd_key(pos));
    if (it == positions_.end()) continue;
    const std::string uci = line.substr(a + 1, b - a - 1);
    for (BookMove& m : it->second)
      if (m.uci == uci && m.name.empty()) {
        m.name = line.substr(b + 1);
        named++;
      }
  }
  message = "gambit book " + path + ": " + std::to_string(positions_.size()) + " positions, " +
            std::to_string(moves) + " moves, " + std::to_string(named) + " names";
  if (skipped) message += ", " + std::to_string(skipped) + " unreadable or illegal entries skipped";
  if (positions_.empty()) message += " (empty: gambit mode stays off)";
  return !positions_.empty();
}

const std::vector<BookMove>* Book::find(const Position& pos) const {
  if (positions_.empty()) return nullptr;
  const auto it = positions_.find(epd_key(pos));
  return it == positions_.end() ? nullptr : &it->second;
}

bool load_positions(const std::string& path, std::vector<Position>& out, std::string& message) {
  std::ifstream in(path);
  if (!in) {
    message = "cannot read " + path;
    return false;
  }
  size_t bad = 0, finished = 0;
  std::string line;
  while (next_line(in, line)) {
    std::istringstream fields(line);
    std::string f[6];
    int n = 0;
    while (n < 6 && fields >> f[n]) n++;
    const auto number = [](const std::string& s) { return !s.empty() && s.find_first_not_of("0123456789") == std::string::npos; };
    std::string fen = f[0] + ' ' + f[1] + ' ' + f[2] + ' ' + f[3];
    if (n == 6 && number(f[4]) && number(f[5])) fen += ' ' + f[4] + ' ' + f[5];
    Position pos;
    if (n < 4 || !pos.set_fen(fen) || pos.attacked(pos.king_sq(pos.stm ^ 1), pos.stm)) {
      bad++;
    } else if (count_legal(pos) == 0) {
      finished++;
    } else {
      out.push_back(pos);
    }
  }
  message = std::to_string(out.size()) + " start positions from " + path;
  if (bad || finished)
    message += " (skipped " + std::to_string(bad) + " unreadable, " + std::to_string(finished) + " without legal moves)";
  return !out.empty();
}

void print_uci_options() {
  std::printf("option name GambitBook type string default <empty>\n");
  std::printf("option name Gambits type check default true\n");
  std::printf("option name GambitMargin type spin default 60 min 0 max 500\n");
  std::printf("option name GambitVariety type spin default 60 min 0 max 100\n");
  std::printf("option name GambitAggression type spin default 70 min 0 max 100\n");
}

bool set_option(Settings& s, const std::string& name, const std::string& value) {
  if (name == "GambitBook") {
    if (value.empty() || value == "<empty>" || value == "<none>") {
      s.book.clear();
      std::printf("info string gambit book cleared\n");
    } else {
      std::string message;
      s.book.load(value, message);
      std::printf("info string %s\n", message.c_str());
    }
  } else if (name == "Gambits") {
    s.enabled = value == "true" || value == "1";
    std::printf("info string Gambits set to %s%s\n", s.enabled ? "true" : "false",
                s.enabled && s.book.empty() ? " (no GambitBook loaded)" : "");
  } else if (name == "GambitMargin") {
    s.margin = std::clamp(std::atoi(value.c_str()), 0, 500);
    std::printf("info string GambitMargin set to %d\n", s.margin);
  } else if (name == "GambitVariety") {
    s.variety = std::clamp(std::atoi(value.c_str()), 0, 100);
    std::printf("info string GambitVariety set to %d\n", s.variety);
  } else if (name == "GambitAggression") {
    s.aggression = std::clamp(std::atoi(value.c_str()), 0, 100);
    std::printf("info string GambitAggression set to %d\n", s.aggression);
  } else {
    return false;
  }
  return true;
}

SearchResult choose(Settings& s, const Position& root, const Limits& limits, const RunSearch& run,
                    const Resume& resume) {
  const std::vector<BookMove>* entries = s.enabled ? s.book.find(root) : nullptr;
  std::vector<std::pair<Move, const BookMove*>> book;
  if (entries)
    for (const BookMove& b : *entries)
      if (const Move m = parse_uci_move(root, b.uci); m != NO_MOVE) book.emplace_back(m, &b);
  if (book.empty()) return run(limits);

  const auto start = std::chrono::steady_clock::now();
  const auto elapsed = [&start] {
    return i64(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count());
  };
  const auto entry = [&book](Move m) -> const BookMove* {
    for (const auto& [move, b] : book)
      if (move == m) return b;
    return nullptr;
  };

  // 1. The engine's own search, with NORMAL_SHARE of the budget.
  Limits own = limits;
  own.root_moves.clear();
  scale(own.soft_ms, NORMAL_SHARE);
  scale(own.hard_ms, NORMAL_SHARE);
  scale(own.nodes, NORMAL_SHARE);
  scale(own.soft_nodes, NORMAL_SHARE);
  const SearchResult normal = run(own);
  if (normal.depth == 0) return normal;  // stopped before its first iteration finished
  u64 nodes = normal.nodes;

  std::vector<Candidate> picks;
  const BookMove* normal_book = entry(normal.best);
  if (normal_book) picks.push_back({normal.best, normal_book, normal.score, normal.depth});
  else if (s.aggression > 0) picks.push_back({normal.best, nullptr, normal.score, normal.depth});
  // GambitAggression widens the margin by 3 cp per point and gives named gambits a selection
  // bonus. The normal move stays in the pool, so the engine plays it when the brilliant move is
  // too much worse and the gambit when it is close enough.
  const int margin = std::min(s.margin + 3 * s.aggression, 500);
  const int threshold = normal.score - margin;
  std::vector<Move> rest;
  for (const auto& [move, b] : book)
    if (move != normal.best) rest.push_back(move);

  // 2. Searches restricted to the book moves not scored yet, to the normal search's depth with the
  //    rest of the budget: the best book move, or (GambitVariety > 0) each next-best one while it
  //    stays within the margin and time remains.
  std::string tried;
  int searches = 0;
  bool need_more = s.aggression > 0 || picks.empty();
  while ((need_more || s.variety > 0) && !rest.empty() && resume()) {
    Limits l = limits;
    l.root_moves = rest;
    l.depth = std::min(limits.depth, normal.depth);
    const i64 used = elapsed();
    if (limits.hard_ms) {
      if (used >= limits.hard_ms) break;
      l.hard_ms = limits.hard_ms - used;
    }
    if (limits.soft_ms) {
      l.soft_ms = std::max(limits.soft_ms - used, std::max<i64>(1, limits.soft_ms * MIN_BOOK_SHARE / 100));
      if (l.hard_ms) l.soft_ms = std::min(l.soft_ms, l.hard_ms);
    }
    if (limits.nodes) {
      if (nodes >= limits.nodes) break;
      l.nodes = limits.nodes - nodes;
    }
    if (limits.soft_nodes) l.soft_nodes = std::max<u64>(1, limits.soft_nodes - std::min(nodes, limits.soft_nodes - 1));
    const SearchResult r = run(l);
    nodes += r.nodes;
    searches++;
    const auto it = std::find(rest.begin(), rest.end(), r.best);
    if (it == rest.end() || r.depth == 0 || r.depth < normal.depth - MAX_DEPTH_GAP) {
      tried += " stopped at depth " + std::to_string(r.depth);
      break;
    }
    tried += ' ' + move_to_uci(r.best) + ' ' + score_text(r.score) + " d" + std::to_string(r.depth);
    if (r.score < threshold) break;
    picks.push_back({r.best, entry(r.best), r.score, r.depth});
    rest.erase(it);
    need_more = false;
    if (limits.soft_ms && elapsed() >= limits.soft_ms) break;
  }
  // 3. Pick the best move or a brilliant book move. GambitAggression adds up to 2 cp per point
  //    (max +200) to a named gambit/sacrifice/trap/attack, so a sound sacrifice can beat the
  //    engine's own move; its raw score still has to be inside the widened margin to be here.
  const auto value = [&s](const Candidate& c) {
    const double bonus = s.aggression > 0 && c.book && brilliant_name(c.book->name) ? 2.0 * s.aggression : 0.0;
    return double(c.score) + bonus;
  };
  const Candidate* pick = nullptr;
  if (!picks.empty()) {
    pick = &*std::max_element(picks.begin(), picks.end(),
                              [&](const Candidate& a, const Candidate& b) { return value(a) < value(b); });
    if (s.variety > 0 && picks.size() > 1) {
      const double temperature = std::max(1.0, s.margin * s.variety / 100.0), power = s.variety / 100.0;
      const double best_value = value(*pick);
      std::vector<double> weights;
      double total = 0;
      for (const Candidate& c : picks) {
        weights.push_back(std::pow(double(c.book ? c.book->weight : 1), power) *
                          std::exp((value(c) - best_value) / temperature));
        total += weights.back();
      }
      double x = double(s.rng.next() >> 11) * 0x1.0p-53 * total;
      tried += "; chances";
      for (size_t i = 0; i < picks.size(); i++) {
        char share[32];
        std::snprintf(share, sizeof(share), " %.0f%%", 100 * weights[i] / total);
        tried += ' ' + move_to_uci(picks[i].move) + share;
      }
      for (size_t i = 0; i < picks.size(); i++)
        if ((x -= weights[i]) < 0 || i + 1 == picks.size()) {
          pick = &picks[i];
          break;
        }
    }
  }

  SearchResult out = pick ? SearchResult{pick->move, pick->score, pick->depth, nodes} : normal;
  out.nodes = nodes;
  const i64 ms = elapsed();
  std::printf("info string gambit check: normal %s %s d%d%s; %zu book moves%s%s; margin %d; play %s (%s) after %lld ms\n",
              move_to_uci(normal.best).c_str(), score_text(normal.score).c_str(), normal.depth,
              entry(normal.best) ? " (book move)" : "", book.size(), searches ? "; book search" : "", tried.c_str(),
              margin, move_to_uci(out.best).c_str(),
              pick && pick->move != normal.best ? "gambit" : "normal", (long long)ms);
  if (searches)  // the last search printed restricted lines: report the chosen move last
    std::printf("info depth %d score %s nodes %llu time %lld pv %s\n", out.depth, score_text(out.score).c_str(),
                (unsigned long long)nodes, (long long)ms, move_to_uci(out.best).c_str());
  if (pick && pick->book)
    std::printf("info string gambit %s%s%s\n", move_to_uci(pick->move).c_str(), pick->book->name.empty() ? "" : " ",
                pick->book->name.c_str());
  std::fflush(stdout);
  return out;
}

}  // namespace gambit
