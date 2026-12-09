#pragma once

#include <chrono>
#include <functional>
#include <string>
#include <unordered_map>
#include <vector>

#include "search.h"

// Gambit mode (docs/gambits.md): a plain-text book of gambit lines, and at every book position the
// choice between the engine's own best move and the best-scoring book move.
namespace gambit {

struct BookMove {
  std::string uci;
  int weight = 1;
  std::string name;
};

class Book {
 public:
  // One position per line: "<EPD>;<uci> <weight> [<uci> <weight> ...]"; '#' starts a comment line.
  // Move names come from the same path with its extension replaced by ".names", if that file
  // exists: "<EPD>;<uci>;<name>" per line.
  bool load(const std::string& path, std::string& message);
  void clear() { positions_.clear(); }
  bool empty() const { return positions_.empty(); }
  const std::vector<BookMove>* find(const Position& pos) const;

 private:
  std::unordered_map<std::string, std::vector<BookMove>> positions_;
};

struct Settings {
  bool enabled = true;   // Gambits (no book loaded means no effect)
  int margin = 60;       // GambitMargin, centipawns
  int variety = 60;      // GambitVariety, 0..100
  int aggression = 70;   // GambitAggression, 0..100: selection bonus for named sacrifices
  Book book;             // GambitBook
  Rng rng{u64(std::chrono::steady_clock::now().time_since_epoch().count())};
};

// The book key of a position: the first four FEN fields, with the en passant square only when an
// en passant capture is legal (the convention of python-chess's Board.epd()).
std::string epd_key(const Position& pos);

// Start positions, one FEN or EPD per line (four fields plus optional move counters); positions
// without a legal move are left out.
bool load_positions(const std::string& path, std::vector<Position>& out, std::string& message);

void print_uci_options();
// Applies GambitBook, Gambits, GambitMargin or GambitVariety; false for any other option name.
bool set_option(Settings& s, const std::string& name, const std::string& value);

// Runs one search on all threads and returns the main thread's result (nodes of all threads).
using RunSearch = std::function<SearchResult(const Limits&)>;
// Re-arms the stop flag between two searches; false when the GUI asked to stop.
using Resume = std::function<bool()>;

// The move to play at root. With gambits off or outside the book this is exactly run(limits).
// In the book: a normal search with part of the budget, then (unless its best move is a book move)
// searches restricted to the book moves with the rest; a book move is played when its score is
// at least the normal best score minus the margin. The total stays within limits.
SearchResult choose(Settings& s, const Position& root, const Limits& limits, const RunSearch& run,
                    const Resume& resume);

}  // namespace gambit
