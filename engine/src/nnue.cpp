#include "nnue.h"

#include <algorithm>
#include <atomic>
#include <cstring>
#include <fstream>

#if defined(__AVX2__)
#include <immintrin.h>
#endif

namespace nnue {

namespace {

std::atomic<u64> next_uid{0};

// --- Pawn-pair block (v3) -------------------------------------------------------------------------------
// The compact index table is generated once at compile time: the pair of ids a < b gets the next index when
// their files are equal or adjacent (everything else stays 0xFFFF). Ids are colour * 48 + (square - a2).
constexpr int pp_file(int id) { return (id % 48) & 7; }

constexpr std::array<u16, PP_TABLE_SIZE> make_pp_table() {
  std::array<u16, PP_TABLE_SIZE> t{};
  for (u16& v : t) v = 0xFFFF;
  u16 n = 0;
  for (int a = 0; a < 96; a++)
    for (int b = a + 1; b < 96; b++) {
      const int d = pp_file(a) - pp_file(b);
      if (d >= -1 && d <= 1) t[size_t(a) * 96 + b] = t[size_t(b) * 96 + a] = n++;
    }
  return t;
}

constexpr std::array<u64, 64> make_pp_near() {
  std::array<u64, 64> t{};
  for (int sq = 0; sq < 64; sq++)
    for (int s = 8; s <= 55; s++) {
      const int d = file_of(s) - file_of(sq);
      if (s != sq && d >= -1 && d <= 1) t[sq] |= bb(s);
    }
  return t;
}

}  // namespace

const std::array<u16, PP_TABLE_SIZE> PP_TABLE = make_pp_table();
const std::array<u64, 64> PP_NEAR = make_pp_near();

namespace {

// Appends the pairs that involve a changed pawn, exactly once per pair, against the given pawn bitboards.
// `updated` holds the squares whose pawn occupancy changed; it is consumed as the loop walks it upward, which
// is what keeps a pair of two changed pawns from being emitted twice.
void pp_pairs_changed(u64 updated, u64 pawns_w, u64 pawns_b, int perspective, int state, int* out, int& n) {
  u64 u = updated & (pawns_w | pawns_b);
  const u64 unchanged = (pawns_w | pawns_b) & ~updated;
  while (u) {
    const int a = pop_lsb(u);
    u64 partners = PP_NEAR[a] & (unchanged | u);
    const int color_a = int(pawns_b >> a) & 1;
    while (partners) {
      const int b = pop_lsb(partners);
      out[n++] = pp_feature(perspective, state, color_a, a, int(pawns_b >> b) & 1, b);
    }
  }
}

template <class T>
bool read_into(std::ifstream& in, std::vector<T>& v) {
  in.read(reinterpret_cast<char*>(v.data()), std::streamsize(v.size() * sizeof(T)));
  return bool(in);
}

// Attacks of the piece on `sq` under the current occupancy.
u64 attacks_from(const Position& pos, int sq, int piece) {
  switch (type_of(piece)) {
    case PAWN: return PAWN_ATTACKS[color_of(piece)][sq];
    case KNIGHT: return KNIGHT_ATTACKS[sq];
    case BISHOP: return bishop_attacks(sq, pos.all);
    case ROOK: return rook_attacks(sq, pos.all);
    case QUEEN: return queen_attacks(sq, pos.all);
    default: return KING_ATTACKS[sq];
  }
}

// A single threat feature: attacker piece on `a`, victim piece on `v`. THREAT_INPUTS = 2 * 6 * 6 * 9 = 648 rows
// (attacker side, attacker type, victim type, victim offset from the attacker clamped to one step), so the file
// format is fixed; only the pawn and knight attacker rows are ever active because slider threats need magic lookups
// on every square whose occupancy changes and measured ~30% NPS, while pawn/knight threats are the part that carries
// the signal and cost almost nothing. Squares are oriented like the piece features, so the relation is mirror-safe.
int threat_index(int perspective, int state, const Position& pos, int a, int v) {
  const int x = orient(perspective, state);
  const int df = std::clamp(file_of(v ^ x) - file_of(a ^ x), -1, 1) + 1;
  const int dr = std::clamp(rank_of(v ^ x) - rank_of(a ^ x), -1, 1) + 1;
  const int attacker = pos.board[a], victim = pos.board[v];
  return (((color_of(attacker) != perspective) * 6 + type_of(attacker)) * 6 + type_of(victim)) * 9 + df * 3 + dr;
}

// Victim squares attacked by the piece on `a`, or 0 when that piece is absent or is a slider.
u64 threat_victims(const Position& pos, int a) {
  const int piece = pos.board[a];
  if (piece == NO_PIECE) return 0;
  const int ptype = type_of(piece);
  if (ptype != PAWN && ptype != KNIGHT) return 0;
  return attacks_from(pos, a, piece) & pos.occ[color_of(piece) ^ 1];
}

// Appends the threats of the single piece on `a` (empty when the square is empty or the piece is a slider).
void threat_features_of(const Position& pos, int a, int perspective, int state, int* out, int& n) {
  n = 0;
  for (u64 victims = threat_victims(pos, a); victims;) out[n++] = threat_index(perspective, state, pos, a, pop_lsb(victims));
}

// All active threats for one perspective: deterministic order (side, attacker square, victim square).
void threat_active(const Network& net, const Position& pos, int perspective, int state, int* out, int& n) {
  n = 0;
  if (net.block_kind != BLOCK_THREATS) return;
  for (int c = 0; c < 2; c++) {
    for (u64 b = pos.occ[c]; b;) {
      const int a = pop_lsb(b);
      int m = 0;
      threat_features_of(pos, a, perspective, state, out + n, m);
      n += m;
    }
  }
}

// Incremental threat update. A pawn/knight threat pair can change for exactly two reasons: the attacker moved (its
// attacks follow its square), or the victim appeared/disappeared on a square (captured, promoted, or a piece moved
// onto/off it). So the exact delta is (1) the dirty pieces' own victim lists before and after the move, and (2) for
// every square whose occupancy changed, the enemy pawns/knights attacking the piece standing there in each position,
// excluding attackers on dirty squares (already counted by (1)). Pairs are perspective-independent, so they are
// collected once per move and then indexed for each perspective. No slider or magic work is involved.
struct ThreatChange {
  u8 a, v, attacker, victim;
  int8_t sign;
};

int threat_changes(const Position& prev, const Position& next, ThreatChange* out) {
  int n = 0;
  auto emit = [&](const Position& pos, int a, int v, int sign) {
    out[n++] = ThreatChange{u8(a), u8(v), u8(pos.board[a]), u8(pos.board[v]), int8_t(sign)};
  };
  u64 moved_prev = 0, moved_next = 0, changed = 0;
  for (int i = 0; i < next.dirty.n; i++) {
    const int from = next.dirty.from[i], to = next.dirty.to[i];
    if (from < 64) {
      moved_prev |= bb(from);
      for (u64 v = threat_victims(prev, from); v;) emit(prev, from, pop_lsb(v), -1);
    }
    if (to < 64) {
      moved_next |= bb(to);
      for (u64 v = threat_victims(next, to); v;) emit(next, to, pop_lsb(v), +1);
    }
  }
  changed = moved_prev | moved_next;
  auto ns_attackers = [](const Position& p, int sq) {
    const int them = color_of(p.board[sq]) ^ 1;
    return (PAWN_ATTACKS[them ^ 1][sq] & p.pcs[them][PAWN]) | (KNIGHT_ATTACKS[sq] & p.pcs[them][KNIGHT]);
  };
  for (u64 c = changed; c;) {
    const int sq = pop_lsb(c);
    if (prev.board[sq] != NO_PIECE)
      for (u64 a = ns_attackers(prev, sq) & ~moved_prev; a;) emit(prev, pop_lsb(a), sq, -1);
    if (next.board[sq] != NO_PIECE)
      for (u64 a = ns_attackers(next, sq) & ~moved_next; a;) emit(next, pop_lsb(a), sq, +1);
  }
  return n;
}

void threat_apply(const Network& net, i32* vec, const ThreatChange* ch, int n, int perspective, int state) {
  const int pph = net.pp_hidden;
  const int x = orient(perspective, state);
  for (int k = 0; k < n; k++) {
    const ThreatChange& c = ch[k];
    const int df = std::clamp(file_of(c.v ^ x) - file_of(c.a ^ x), -1, 1) + 1;
    const int dr = std::clamp(rank_of(c.v ^ x) - rank_of(c.a ^ x), -1, 1) + 1;
    const int f = (((color_of(c.attacker) != perspective) * 6 + type_of(c.attacker)) * 6 + type_of(c.victim)) * 9 +
                  df * 3 + dr;
    const i16* w = &net.pp_weights[size_t(f) * pph];
    if (c.sign > 0)
      for (int j = 0; j < pph; j++) vec[j] += w[j];
    else
      for (int j = 0; j < pph; j++) vec[j] -= w[j];
  }
}

// Sums the sparse branch (pawn pairs or threats) for one perspective into vec[0..pp_hidden), bias included.
void block_refresh(const Network& net, const Position& pos, int perspective, int state, i32* vec) {
  const int pph = net.pp_hidden;
  for (int i = 0; i < pph; i++) vec[i] = net.pp_bias[i];
  int feats[PP_MAX], n = 0;
  if (net.block_kind == BLOCK_THREATS)
    threat_active(net, pos, perspective, state, feats, n);
  else
    pp_active(net, pos, perspective, state, feats, n);
  for (int k = 0; k < n; k++) {
    const i16* w = &net.pp_weights[size_t(feats[k]) * pph];
    for (int i = 0; i < pph; i++) vec[i] += w[i];
  }
}

// Recomputes half `p` of `acc` from scratch for king state `state`.
void refresh_half(const Network& net, Accumulator& acc, int p, int state, const Position& pos) {
  const int h = net.hidden;
  i16* a = acc.v[p];
  std::memcpy(a, net.ft_bias.data(), size_t(h) * sizeof(i16));
  for (u64 b = pos.all; b;) {
    const int sq = pop_lsb(b);
    const i16* w = &net.ft_weights[size_t(feature(p, state, pos.board[sq], sq)) * h];
    for (int i = 0; i < h; i++) a[i] = i16(a[i] + w[i]);
  }
  if (net.pp_hidden) block_refresh(net, pos, p, state, acc.pp[p]);
  acc.state[p] = u8(state);
}

}  // namespace

void pp_active(const Network& net, const Position& pos, int perspective, int state, int* out, int& n) {
  n = 0;
  if (net.pp_inputs == 0) return;
  const u64 pawns_b = pos.pcs[BLACK][PAWN];
  u64 u = pos.pcs[WHITE][PAWN] | pawns_b;
  while (u) {
    const int a = pop_lsb(u);
    u64 partners = PP_NEAR[a] & u;
    const int color_a = int(pawns_b >> a) & 1;
    while (partners && n < PP_MAX) {
      const int b = pop_lsb(partners);
      out[n++] = pp_feature(perspective, state, color_a, a, int(pawns_b >> b) & 1, b);
    }
  }
}

bool Network::load(const std::string& file, std::string& error) {
  std::ifstream in(file, std::ios::binary);
  if (!in) {
    error = "cannot open " + file;
    return false;
  }
  char magic[4];
  u32 ver = 0;
  in.read(magic, 4);
  in.read(reinterpret_cast<char*>(&ver), sizeof(ver));
  if (!in || std::memcmp(magic, "NXNN", 4) != 0) {
    error = file + " is not a Trident (NXNN) network";
    return false;
  }
  u32 h = 0, ib = 1, ob = 1, flags = 0, pp = 0, pph = 0;
  u8 lay[64] = {};
  if (ver == 1) {
    u32 rest[2];  // hidden, reserved
    in.read(reinterpret_cast<char*>(rest), sizeof(rest));
    h = rest[0];
  } else if (ver == 2) {
    u32 rest[4];  // hidden, input buckets, output buckets, flags
    in.read(reinterpret_cast<char*>(rest), sizeof(rest));
    in.read(reinterpret_cast<char*>(lay), sizeof(lay));
    h = rest[0];
    ib = rest[1];
    ob = rest[2];
    flags = rest[3];
  } else if (ver == 3 || ver == 4) {
    u32 rest[6];  // hidden, input buckets, output buckets, flags, block inputs, block hidden
    in.read(reinterpret_cast<char*>(rest), sizeof(rest));
    in.read(reinterpret_cast<char*>(lay), sizeof(lay));
    h = rest[0];
    ib = rest[1];
    ob = rest[2];
    flags = rest[3];
    pp = rest[4];
    pph = rest[5];
    block_kind = ver == 3 ? BLOCK_PAWN_PAIRS : BLOCK_THREATS;
  } else {
    error = "unsupported network version " + std::to_string(ver) + " in " + file;
    return false;
  }
  if (!in) {
    error = file + " is truncated";
    return false;
  }
  if (h == 0 || h > u32(MAX_HIDDEN) || h % 16 != 0) {
    error = "unsupported network layout in " + file;
    return false;
  }
  if (ver >= 2) {
    if (ib < 1 || ib > u32(MAX_INPUT_BUCKETS) || (ob != 1 && ob != 8) || (flags & ~FLAG_MIRROR)) {
      error = "unsupported v" + std::to_string(ver) + " network layout in " + file + " (input buckets " +
              std::to_string(ib) + ", output buckets " + std::to_string(ob) + ", flags " +
              std::to_string(flags) + ")";
      return false;
    }
    for (const u8 b : lay)
      if (b >= ib) {
        error = "bad king bucket layout in " + file;
        return false;
      }
  }
  const int want = block_kind == BLOCK_THREATS ? THREAT_INPUTS : PP_INPUTS;
  if (pp != 0 && pp != u32(want)) {
    error = "unsupported " + std::string(block_kind == BLOCK_THREATS ? "threat" : "pawn-pair") +
            " input count " + std::to_string(pp) + " in " + file;
    return false;
  }
  if ((pp == 0) != (pph == 0) || pph > u32(MAX_PP_HIDDEN) || pph % 16 != 0) {
    error = "unsupported sparse branch width " + std::to_string(pph) + " in " + file;
    return false;
  }
  std::vector<i16> fw(size_t(ib) * INPUTS * h), fb(h), pw(size_t(pp) * pph), pb(pph);
  std::vector<i16> ow(size_t(ob) * (2 * h + 2 * pph));
  std::vector<i32> obias(ob);
  if (!read_into(in, fw) || !read_into(in, fb) || !read_into(in, pw) || !read_into(in, pb) ||
      !read_into(in, ow) || !read_into(in, obias)) {
    error = file + " is truncated";
    return false;
  }
  if (ver >= 2 && in.peek() != std::char_traits<char>::eof()) {
    error = file + " is longer than its header says";
    return false;
  }
  version = int(ver);
  hidden = int(h);
  input_buckets = int(ib);
  output_buckets = int(ob);
  mirror = (flags & FLAG_MIRROR) != 0;
  block_inputs = int(pp);
  pp_inputs = int(pp);
  pp_hidden = int(pph);
  std::memcpy(layout, lay, sizeof(layout));
  for (int p = 0; p < 2; p++)
    for (int sq = 0; sq < 64; sq++) {
      const int flip = mirror && file_of(sq) >= 4 ? 1 : 0;
      king_state[p][sq] = u8(layout[sq ^ orient(p, flip)] * 2 + flip);
    }
  ft_weights = std::move(fw);
  ft_bias = std::move(fb);
  pp_weights = std::move(pw);
  pp_bias = std::move(pb);
  out_weights = std::move(ow);
  out_bias = std::move(obias);
  path = file;
  uid = ++next_uid;
  simd_safe = std::all_of(out_weights.begin(), out_weights.end(), [](i16 w) { return w >= -127 && w <= 127; });
  return true;
}

std::string Network::describe() const {
  std::string s = "NXNN v" + std::to_string(version) + ", hidden " + std::to_string(hidden);
  if (version >= 2)
    s += ", " + std::to_string(input_buckets) + " input bucket" + (input_buckets == 1 ? "" : "s") +
         (mirror ? " mirrored" : "") + ", " + std::to_string(output_buckets) + " output bucket" +
         (output_buckets == 1 ? "" : "s");
  if (pp_inputs) {
    const char* what = block_kind == BLOCK_THREATS ? " threat inputs to " : " pawn-pair inputs to ";
    s += ", " + std::to_string(pp_inputs) + what + std::to_string(pp_hidden);
  }
  return s;
}

void RefreshCache::reset(const Network& net) {
  uid_ = net.uid;
  hidden_ = net.hidden;
  states_ = 2 * net.input_buckets;
  pp_hidden_ = net.pp_hidden;
  const size_t n = size_t(2) * states_;
  entries_.assign(n, Entry{});
  values_.resize(n * hidden_);
  for (size_t e = 0; e < n; e++) std::memcpy(&values_[e * hidden_], net.ft_bias.data(), size_t(hidden_) * sizeof(i16));
  pp_values_.resize(n * pp_hidden_);
  for (size_t e = 0; e < n; e++)
    for (int i = 0; i < pp_hidden_; i++) pp_values_[e * pp_hidden_ + i] = net.pp_bias[i];
}

void RefreshCache::attach(const Network& net) {
  if (!attached_to(net)) reset(net);
}

void RefreshCache::refresh(const Network& net, Accumulator& acc, int p, int state, const Position& pos) {
  const int h = net.hidden;
  const size_t slot = size_t(p) * states_ + state;
  Entry& e = entries_[slot];
  i16* cached = &values_[slot * h];
  const int base = (state >> 1) * INPUTS, x = orient(p, state);
  int add[PP_MAX + 64], sub[PP_MAX + 64], na = 0, ns = 0;
  const u64 was_w = e.pieces[WHITE][PAWN], was_b = e.pieces[BLACK][PAWN];
  for (int c = 0; c < 2; c++) {
    const int side = base + (c == p ? 0 : 384);
    for (int t = 0; t < 6; t++) {
      const u64 now = pos.pcs[c][t], was = e.pieces[c][t];
      for (u64 b = now & ~was; b;) add[na++] = side + t * 64 + (pop_lsb(b) ^ x);
      for (u64 b = was & ~now; b;) sub[ns++] = side + t * 64 + (pop_lsb(b) ^ x);
      e.pieces[c][t] = now;
    }
  }
  const i16* weights = net.ft_weights.data();
  int ia = 0, is = 0;
  for (; ia < na && is < ns; ia++, is++) {
    const i16* a = weights + size_t(add[ia]) * h;
    const i16* s = weights + size_t(sub[is]) * h;
    for (int i = 0; i < h; i++) cached[i] = i16(cached[i] + a[i] - s[i]);
  }
  for (; ia + 1 < na; ia += 2) {
    const i16* a = weights + size_t(add[ia]) * h;
    const i16* b = weights + size_t(add[ia + 1]) * h;
    for (int i = 0; i < h; i++) cached[i] = i16(cached[i] + a[i] + b[i]);
  }
  for (; ia < na; ia++) {
    const i16* a = weights + size_t(add[ia]) * h;
    for (int i = 0; i < h; i++) cached[i] = i16(cached[i] + a[i]);
  }
  for (; is < ns; is++) {
    const i16* s = weights + size_t(sub[is]) * h;
    for (int i = 0; i < h; i++) cached[i] = i16(cached[i] - s[i]);
  }
  std::memcpy(acc.v[p], cached, size_t(h) * sizeof(i16));
  if (pp_hidden_) {
    i32* pp = &pp_values_[slot * pp_hidden_];
    if (net.block_kind == BLOCK_THREATS) {
      block_refresh(net, pos, p, state, pp);  // threats change with any move; recompute the set
    } else {
      const u64 now_w = pos.pcs[WHITE][PAWN], now_b = pos.pcs[BLACK][PAWN];
      const u64 updated = (now_w ^ was_w) | (now_b ^ was_b);
      if (updated) {
        const int pph = pp_hidden_;
        int rows[PP_MAX];
        int nrows = 0;
        pp_pairs_changed(updated, was_w, was_b, p, state, rows, nrows);
        for (int k = 0; k < nrows; k++) {
          const i16* w = &net.pp_weights[size_t(rows[k]) * pph];
          for (int i = 0; i < pph; i++) pp[i] -= w[i];
        }
        nrows = 0;
        pp_pairs_changed(updated, now_w, now_b, p, state, rows, nrows);
        for (int k = 0; k < nrows; k++) {
          const i16* w = &net.pp_weights[size_t(rows[k]) * pph];
          for (int i = 0; i < pph; i++) pp[i] += w[i];
        }
      }
    }
    std::memcpy(acc.pp[p], pp, size_t(pp_hidden_) * sizeof(i32));
  }
  acc.state[p] = u8(state);
}

void refresh(const Network& net, Accumulator& acc, const Position& pos) {
  for (int p = 0; p < 2; p++) refresh_half(net, acc, p, king_state(net, p, pos), pos);
}

void refresh(const Network& net, Accumulator& acc, const Position& pos, RefreshCache& cache) {
  for (int p = 0; p < 2; p++) cache.refresh(net, acc, p, king_state(net, p, pos), pos);
}

void update(const Network& net, Accumulator& dst, const Accumulator& src, const Position& prev, const Position& next,
            RefreshCache* cache) {
  const int h = net.hidden;
  const DirtyPieces& dirty = next.dirty;
  const u64 now_w = next.pcs[WHITE][PAWN], now_b = next.pcs[BLACK][PAWN];
  u64 was_w = now_w, was_b = now_b;
  // Reconstruct the previous pawn sets from the dirty entries. A pawn that left `from` (moved, was captured, or
  // promoted) was a pawn there, which restores the moving pawn's origin and every captured pawn's square (including
  // en passant), each into its own colour. A pawn that arrived at `to` replaced whatever was there, so the mover's
  // own colour did not have a pawn on `to` before the move; removing it from the mover's set is unconditional. A
  // captured pawn on `to` belongs to the other colour and is already restored by its own entry above.
  for (int i = 0; i < dirty.n; i++) {
    if (type_of(dirty.piece[i]) != PAWN || dirty.from[i] == NO_SQ) continue;
    u64& was = color_of(dirty.piece[i]) == WHITE ? was_w : was_b;
    was |= bb(dirty.from[i]);
  }
  for (int i = 0; i < dirty.n; i++) {
    if (type_of(dirty.piece[i]) != PAWN || dirty.to[i] == NO_SQ) continue;
    u64& was = color_of(dirty.piece[i]) == WHITE ? was_w : was_b;
    was &= ~bb(dirty.to[i]);
  }
  const u64 pawn_updated = (now_w ^ was_w) | (now_b ^ was_b);
  ThreatChange tchanges[256];  // <= 3 movers * 8 * 2 + 6 squares * 18 attackers * 2
  int ntchanges = -1;  // computed lazily, once, the first time a perspective needs it
  for (int p = 0; p < 2; p++) {
    const int state = king_state(net, p, next);
    if (state != src.state[p]) {
      if (cache)
        cache->refresh(net, dst, p, state, next);
      else
        refresh_half(net, dst, p, state, next);
      continue;
    }
    dst.state[p] = u8(state);
    const i16* add[3];
    const i16* sub[3];
    int na = 0, ns = 0;
    for (int i = 0; i < dirty.n; i++) {
      if (dirty.from[i] != NO_SQ) sub[ns++] = &net.ft_weights[size_t(feature(p, state, dirty.piece[i], dirty.from[i])) * h];
      if (dirty.to[i] != NO_SQ) add[na++] = &net.ft_weights[size_t(feature(p, state, dirty.piece[i], dirty.to[i])) * h];
    }
    const i16* in = src.v[p];
    i16* out = dst.v[p];
    if (na == 1 && ns == 1) {
      for (int i = 0; i < h; i++) out[i] = i16(in[i] + add[0][i] - sub[0][i]);
    } else if (na == 1 && ns == 2) {
      for (int i = 0; i < h; i++) out[i] = i16(in[i] + add[0][i] - sub[0][i] - sub[1][i]);
    } else if (na == 2 && ns == 2) {
      for (int i = 0; i < h; i++) out[i] = i16(in[i] + add[0][i] + add[1][i] - sub[0][i] - sub[1][i]);
    } else {
      std::memcpy(out, in, size_t(h) * sizeof(i16));
      for (int k = 0; k < na; k++)
        for (int i = 0; i < h; i++) out[i] = i16(out[i] + add[k][i]);
      for (int k = 0; k < ns; k++)
        for (int i = 0; i < h; i++) out[i] = i16(out[i] - sub[k][i]);
    }
    const int pph = net.pp_hidden;
    if (pph == 0) continue;
    i32* pout = dst.pp[p];
    if (net.block_kind == BLOCK_THREATS) {
      std::memcpy(pout, src.pp[p], size_t(pph) * sizeof(i32));
      if (ntchanges < 0) ntchanges = threat_changes(prev, next, tchanges);
      threat_apply(net, pout, tchanges, ntchanges, p, state);
      continue;
    }
    const i32* pin = src.pp[p];
    if (pawn_updated == 0) {
      std::memcpy(pout, pin, size_t(pph) * sizeof(i32));
      continue;
    }
    int rows[PP_MAX];
    int nrows = 0;
    pp_pairs_changed(pawn_updated, was_w, was_b, p, state, rows, nrows);
    std::memcpy(pout, pin, size_t(pph) * sizeof(i32));
    for (int k = 0; k < nrows; k++) {
      const i16* w = &net.pp_weights[size_t(rows[k]) * pph];
      for (int i = 0; i < pph; i++) pout[i] -= w[i];
    }
    nrows = 0;
    pp_pairs_changed(pawn_updated, now_w, now_b, p, state, rows, nrows);
    for (int k = 0; k < nrows; k++) {
      const i16* w = &net.pp_weights[size_t(rows[k]) * pph];
      for (int i = 0; i < pph; i++) pout[i] += w[i];
    }
  }
}

bool matches_refresh(const Network& net, const Accumulator& acc, const Position& pos) {
  static thread_local Accumulator ref;
  refresh(net, ref, pos);
  for (int p = 0; p < 2; p++) {
    if (acc.state[p] != ref.state[p]) return false;
    for (int i = 0; i < net.hidden; i++)
      if (acc.v[p][i] != ref.v[p][i]) return false;
    for (int i = 0; i < net.pp_hidden; i++)
      if (acc.pp[p][i] != ref.pp[p][i]) return false;
  }
  return true;
}

void copy(const Network& net, Accumulator& dst, const Accumulator& src) {
  for (int p = 0; p < 2; p++) {
    std::memcpy(dst.v[p], src.v[p], size_t(net.hidden) * sizeof(i16));
    std::memcpy(dst.pp[p], src.pp[p], size_t(net.pp_hidden) * sizeof(i32));
    dst.state[p] = src.state[p];
  }
}

namespace {

int finish(i32 bias, i64 sum) {
  sum /= QA;
  sum += bias;
  return int(sum * SCALE / (QA * QB));
}

// The pawn-pair branch is already accumulated in acc.pp; this applies SCReLU and folds it into the output sum.
i64 pp_sum(const Network& net, const Accumulator& acc, int stm, int bucket) {
  const int pph = net.pp_hidden;
  if (pph == 0) return 0;
  const i16* w = net.out_weights.data() + size_t(bucket) * (2 * net.hidden + 2 * pph) + 2 * net.hidden;
  i64 sum = 0;
  for (int half = 0; half < 2; half++) {
    const i32* v = acc.pp[half == 0 ? stm : stm ^ 1];
    for (int i = 0; i < pph; i++) {
      const i32 x = std::clamp(v[i], 0, QA);
      sum += i64(x * w[half * pph + i]) * x;
    }
  }
  return sum;
}

}  // namespace

int evaluate_scalar(const Network& net, const Accumulator& acc, int stm, int bucket) {
  const int h = net.hidden;
  const i16* us = acc.v[stm];
  const i16* them = acc.v[stm ^ 1];
  const i16* w = net.out_weights.data() + size_t(bucket) * (2 * h + 2 * net.pp_hidden);
  i64 sum = pp_sum(net, acc, stm, bucket);
  for (int i = 0; i < h; i++) {
    const i32 x = std::clamp<i32>(us[i], 0, QA);
    sum += i64(x * w[i]) * x;
  }
  for (int i = 0; i < h; i++) {
    const i32 x = std::clamp<i32>(them[i], 0, QA);
    sum += i64(x * w[h + i]) * x;
  }
  return finish(net.out_bias[bucket], sum);
}

#if defined(__AVX2__)
// Exact AVX2 path for nets whose output weights do not fit the 16-bit fast path. Each term
// x*w*x is at most 255*255*32768 < 2^31, so it is exact in 32 bits; terms are widened to 64 bits
// before summing. Bit-identical to evaluate_scalar.
static int evaluate_avx2_wide(const Network& net, const Accumulator& acc, int stm, int bucket) {
  const int h = net.hidden;
  const __m256i zero = _mm256_setzero_si256();
  const __m256i qa = _mm256_set1_epi32(QA);
  const i16* weights = net.out_weights.data() + size_t(bucket) * (2 * h + 2 * net.pp_hidden);
  i64 total = pp_sum(net, acc, stm, bucket);
  __m256i sum64 = _mm256_setzero_si256();
  for (int half = 0; half < 2; half++) {
    const i16* a = acc.v[half == 0 ? stm : stm ^ 1];
    const i16* w = weights + half * h;
    int i = 0;
    for (; i + 8 <= h; i += 8) {
      __m256i x = _mm256_cvtepi16_epi32(_mm_load_si128(reinterpret_cast<const __m128i*>(a + i)));
      x = _mm256_min_epi32(_mm256_max_epi32(x, zero), qa);
      const __m256i ws = _mm256_cvtepi16_epi32(_mm_loadu_si128(reinterpret_cast<const __m128i*>(w + i)));
      const __m256i t = _mm256_mullo_epi32(_mm256_mullo_epi32(x, ws), x);
      sum64 = _mm256_add_epi64(sum64, _mm256_cvtepi32_epi64(_mm256_castsi256_si128(t)));
      sum64 = _mm256_add_epi64(sum64, _mm256_cvtepi32_epi64(_mm256_extracti128_si256(t, 1)));
    }
    for (; i < h; i++) {
      const i32 x = std::clamp<i32>(a[i], 0, QA);
      total += i64(x * w[i]) * x;
    }
  }
  alignas(32) i64 lanes[4];
  _mm256_store_si256(reinterpret_cast<__m256i*>(lanes), sum64);
  for (const i64 lane : lanes) total += lane;
  return finish(net.out_bias[bucket], total);
}

int evaluate_cpu(const Network& net, const Accumulator& acc, int stm, int bucket) {
  if (!net.simd_safe) return evaluate_avx2_wide(net, acc, stm, bucket);
  const int h = net.hidden;
  const __m256i zero = _mm256_setzero_si256();
  const __m256i qa = _mm256_set1_epi16(QA);
  const i16* weights = net.out_weights.data() + size_t(bucket) * (2 * h + 2 * net.pp_hidden);
  i64 total = pp_sum(net, acc, stm, bucket);
  for (int half = 0; half < 2; half++) {
    const i16* a = acc.v[half == 0 ? stm : stm ^ 1];
    const i16* w = weights + half * h;
    for (int start = 0; start < h; start += 64 * 16) {
      const int end = std::min(h, start + 64 * 16);
      __m256i sum = _mm256_setzero_si256();
      for (int i = start; i < end; i += 16) {
        __m256i x = _mm256_load_si256(reinterpret_cast<const __m256i*>(a + i));
        x = _mm256_min_epi16(_mm256_max_epi16(x, zero), qa);
        const __m256i ws = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(w + i));
        sum = _mm256_add_epi32(sum, _mm256_madd_epi16(_mm256_mullo_epi16(x, ws), x));
      }
      alignas(32) i32 lanes[8];
      _mm256_store_si256(reinterpret_cast<__m256i*>(lanes), sum);
      for (const i32 lane : lanes) total += lane;
    }
  }
  return finish(net.out_bias[bucket], total);
}
#else
int evaluate_cpu(const Network& net, const Accumulator& acc, int stm, int bucket) {
  return evaluate_scalar(net, acc, stm, bucket);
}
#endif

int evaluate(const Network& net, const Accumulator& acc, int stm, int bucket) {
  if (net.pp_hidden == 0 && net.output_buckets == 1 && gpu_enabled()) {
    const int v = evaluate_gpu(net, acc, stm);
    if (v != GPU_FAIL) return v;
  }
  return evaluate_cpu(net, acc, stm, bucket);
}

int evaluate(const Network& net, const Accumulator& acc, const Position& pos) {
  return evaluate(net, acc, pos.stm, output_bucket(net, pos));
}

}
