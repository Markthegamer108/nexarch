#pragma once

#include <array>
#include <string>
#include <vector>

#include "position.h"

namespace nnue {

// Network file formats (see docs/nnue-v2.md and docs/nnue-v3.md):
//   NXNN v1: 768 inputs, one output.
//   NXNN v2: input_buckets x 768 inputs selected by each side's king square (optionally mirrored so that
//            king is always on files a-d), and output_buckets output layers selected by the piece count.
//   NXNN v3: v2 plus a narrow pawn-pair branch: PP_INPUTS sparse inputs feed a PP_HIDDEN-wide second feature
//            layer whose SCReLU output is concatenated to the piece accumulator before the output layer.
// All load into the same Network; a v1 file is a v2 network with 1 input bucket, no mirroring, 1 output.
constexpr int INPUTS = 768;       // piece features per input bucket
constexpr int PP_INPUTS = 1536;   // pawn-pair features (v3)
constexpr int PP_MAX = 128;       // most active pawn pairs a position can have (16 pawns in three files)
constexpr int THREAT_INPUTS = 648;  // threat features (v4)
constexpr int THREAT_MAX = 128;     // cap on active threats per perspective
// Sparse branch kinds: v3 stores pawn pairs, v4 stores attacker->victim threats. Both share the same narrow-branch
// evaluation and file layout; only the feature enumeration differs.
constexpr int BLOCK_NONE = 0, BLOCK_PAWN_PAIRS = 1, BLOCK_THREATS = 2;
constexpr int MAX_PP_HIDDEN = 256;
constexpr int MAX_HIDDEN = 4096;
constexpr int MAX_INPUT_BUCKETS = 32;
constexpr int MAX_OUTPUT_BUCKETS = 8;
constexpr int QA = 255;
constexpr int QB = 64;
constexpr int SCALE = 400;
constexpr u32 FLAG_MIRROR = 1;

struct Network {
  int version = 0;
  int hidden = 0;
  int input_buckets = 1;
  int output_buckets = 1;
  bool mirror = false;
  int block_kind = BLOCK_NONE;  // BLOCK_* sparse branch kind
  int block_inputs = 0;         // sparse branch inputs (0 for v1/v2)
  int pp_inputs = 0;  // alias of block_inputs (v3/v4)
  int pp_hidden = 0;  // sparse branch width (0 for v1/v2)
  u8 layout[64] = {};  // input bucket of the perspective-oriented own king square
  // king_state[perspective][own king square] = input bucket * 2 + (1 if that perspective is mirrored)
  u8 king_state[2][64] = {};
  std::vector<i16> ft_weights;   // [input_buckets * 768][hidden]
  std::vector<i16> ft_bias;      // [hidden]
  std::vector<i16> pp_weights;   // [pp_inputs][pp_hidden]
  std::vector<i16> pp_bias;      // [pp_hidden]
  std::vector<i16> out_weights;  // [output_buckets][2 * hidden + pp_hidden]
  std::vector<i32> out_bias;     // [output_buckets]
  std::string path;
  u64 uid = 0;  // new value on every successful load, so caches can tell networks apart
  bool simd_safe = false;
  bool load(const std::string& file, std::string& error);
  std::string describe() const;
};

struct alignas(64) Accumulator {
  i16 v[2][MAX_HIDDEN];
  u8 state[2] = {0, 0};        // king state (bucket * 2 + mirrored) each half was computed for
  i32 pp[2][MAX_PP_HIDDEN];    // v3 pawn-pair branch values per perspective (pp_bias + sum of active rows)
};

// Square XOR for a perspective in a king state: flip ranks for Black, files when mirrored.
inline int orient(int perspective, int state) { return (perspective == WHITE ? 0 : 56) ^ (state & 1 ? 7 : 0); }

inline int feature(int perspective, int state, int piece, int sq) {
  return (state >> 1) * INPUTS + (color_of(piece) == perspective ? 0 : 384) + type_of(piece) * 64 +
         (sq ^ orient(perspective, state));
}

// Pawn-pair block (v3). A pawn id is colour * 48 + (square - a2), so only the 48 pawn squares a2..h7 are used.
// Two pawns form a pair when their files are equal or adjacent; the pair's compact index is fixed by its two ids.
// From a perspective the colours are XORed, so the pair of one's own pawns and the pair of the opponent's pawns
// are different features. Squares are XORed with the perspective's orientation, which keeps the pair relation
// (file distance, ranks a2..h7) and makes the block mirror-safe.
constexpr int PP_TABLE_SIZE = 96 * 96;
extern const std::array<u16, PP_TABLE_SIZE> PP_TABLE;  // 0xFFFF where the two ids do not form a pair
extern const std::array<u64, 64> PP_NEAR;              // same and adjacent files, ranks 2..7, excluding itself

inline int pp_feature(int perspective, int state, int color_a, int sq_a, int color_b, int sq_b) {
  const int x = orient(perspective, state);
  const int ia = (color_a ^ perspective) * 48 + ((sq_a ^ x) - 8);
  const int ib = (color_b ^ perspective) * 48 + ((sq_b ^ x) - 8);
  return PP_TABLE[ia * 96 + ib];
}

// Appends every active pair for the perspective's king state to out[0..n); out must hold PP_MAX entries.
void pp_active(const Network& net, const Position& pos, int perspective, int state, int* out, int& n);

inline int king_state(const Network& net, int perspective, const Position& pos) {
  return net.king_state[perspective][pos.king_sq(perspective)];
}

inline int output_bucket(const Network& net, const Position& pos) {
  if (net.output_buckets == 1) return 0;
  const int b = (popcount(pos.all) - 2) / 4;
  return b < 0 ? 0 : b >= net.output_buckets ? net.output_buckets - 1 : b;
}

// Accumulator refresh cache ("Finny table"): for every perspective and king state it keeps an accumulator
// and the pieces it was computed for, so a refresh only applies the piece differences since its last use.
class RefreshCache {
 public:
  // Binds the cache to `net`; resets it if it was last used with a different network.
  void attach(const Network& net);
  void reset(const Network& net);
  // Recomputes half `perspective` of `acc` for `pos` in king state `state`.
  void refresh(const Network& net, Accumulator& acc, int perspective, int state, const Position& pos);
  bool attached_to(const Network& net) const {
    return uid_ == net.uid && hidden_ == net.hidden && states_ == 2 * net.input_buckets && pp_hidden_ == net.pp_hidden;
  }

 private:
  struct Entry {
    u64 pieces[2][6];
  };
  u64 uid_ = 0;
  int hidden_ = 0;
  int states_ = 0;
  int pp_hidden_ = 0;
  std::vector<Entry> entries_;   // [2][states]
  std::vector<i16> values_;      // [2][states][hidden] piece accumulator
  std::vector<i32> pp_values_;   // [2][states][pp_hidden] pawn-pair branch
};

// Full recomputation of both halves, without a cache (the reference the incremental paths are checked against).
void refresh(const Network& net, Accumulator& acc, const Position& pos);
// Both halves through the cache. The cache must be attached to `net`.
void refresh(const Network& net, Accumulator& acc, const Position& pos, RefreshCache& cache);
// dst = src after the move from `prev` to `next`. A half whose king state changed (its own king moved to another
// bucket or across the mirror line) is refreshed through `cache` if given, else recomputed from scratch.
void update(const Network& net, Accumulator& dst, const Accumulator& src, const Position& prev, const Position& next,
            RefreshCache* cache);
void copy(const Network& net, Accumulator& dst, const Accumulator& src);
// True if `acc` equals a full recomputation for `pos` (debug builds: -DNNUE_VERIFY checks every search evaluation).
bool matches_refresh(const Network& net, const Accumulator& acc, const Position& pos);
int evaluate(const Network& net, const Accumulator& acc, const Position& pos);
int evaluate(const Network& net, const Accumulator& acc, int stm, int bucket);
int evaluate_scalar(const Network& net, const Accumulator& acc, int stm, int bucket);
constexpr int GPU_FAIL = -2147483647 - 1;
bool gpu_init(const Network& net, int device_index, std::string& error);
void gpu_shutdown();
bool gpu_ready();
std::string gpu_info();
void set_gpu(bool on);
bool gpu_enabled();
int evaluate_gpu(const Network& net, const Accumulator& acc, int stm);

}
