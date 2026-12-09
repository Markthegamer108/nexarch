#include "position.h"

#include <cctype>
#include <cstring>
#include <sstream>

namespace zobrist {
u64 piece[12][64], castle[16], ep[8], side;
}

namespace {

constexpr int SEE_VALUE[6] = {100, 300, 300, 500, 900, 0};
constexpr const char* PIECE_CHARS = "PNBRQKpnbrqk";
bool g_chess960 = false;

int see_value(int piece) { return piece == NO_PIECE ? 0 : SEE_VALUE[type_of(piece)]; }

// Squares strictly between a and b on the same rank (castling paths only).
u64 between_rank(int a, int b) {
  const int lo = a < b ? a : b, hi = a < b ? b : a;
  u64 m = 0;
  for (int s = lo + 1; s < hi; s++) m |= bb(s);
  return m;
}

}

void set_chess960(bool on) { g_chess960 = on; }
bool chess960_enabled() { return g_chess960; }

void init_zobrist() {
  Rng rng(0x4E6578617263ULL);
  for (auto& squares : zobrist::piece)
    for (u64& k : squares) k = rng.next();
  for (u64& k : zobrist::castle) k = rng.next();
  for (u64& k : zobrist::ep) k = rng.next();
  zobrist::side = rng.next();
}

void Position::put(int p, int sq) {
  pcs[color_of(p)][type_of(p)] |= bb(sq);
  occ[color_of(p)] |= bb(sq);
  all |= bb(sq);
  board[sq] = u8(p);
  key ^= zobrist::piece[p][sq];
  if (type_of(p) == PAWN)
    pawn_key ^= zobrist::piece[p][sq];
  else
    nonpawn_key[color_of(p)] ^= zobrist::piece[p][sq];
}

void Position::remove(int p, int sq) {
  pcs[color_of(p)][type_of(p)] ^= bb(sq);
  occ[color_of(p)] ^= bb(sq);
  all ^= bb(sq);
  board[sq] = NO_PIECE;
  key ^= zobrist::piece[p][sq];
  if (type_of(p) == PAWN)
    pawn_key ^= zobrist::piece[p][sq];
  else
    nonpawn_key[color_of(p)] ^= zobrist::piece[p][sq];
}

void Position::move_piece(int p, int from, int to) {
  const u64 from_to = bb(from) | bb(to);
  pcs[color_of(p)][type_of(p)] ^= from_to;
  occ[color_of(p)] ^= from_to;
  all ^= from_to;
  board[from] = NO_PIECE;
  board[to] = u8(p);
  key ^= zobrist::piece[p][from] ^ zobrist::piece[p][to];
  if (type_of(p) == PAWN)
    pawn_key ^= zobrist::piece[p][from] ^ zobrist::piece[p][to];
  else
    nonpawn_key[color_of(p)] ^= zobrist::piece[p][from] ^ zobrist::piece[p][to];
}

Position Position::startpos() {
  Position pos;
  pos.set_fen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1");
  return pos;
}

bool Position::set_fen(const std::string& fen) {
  *this = Position{};
  std::memset(board, NO_PIECE, sizeof(board));
  ep = NO_SQ;
  std::istringstream in(fen);
  std::string placement, side, rights, ep_text;
  in >> placement >> side >> rights >> ep_text;
  if (!(in >> halfmove)) halfmove = 0;
  if (!(in >> fullmove)) fullmove = 1;
  if (placement.empty()) return false;

  int rank = 7, file = 0;
  for (const char c : placement) {
    if (c == '/') {
      rank--;
      file = 0;
    } else if (std::isdigit(static_cast<unsigned char>(c))) {
      file += c - '0';
    } else {
      const char* found = std::strchr(PIECE_CHARS, c);
      if (!found || file > 7 || rank < 0) return false;
      put(int(found - PIECE_CHARS), make_sq(file, rank));
      file++;
    }
  }
  if (popcount(pcs[WHITE][KING]) != 1 || popcount(pcs[BLACK][KING]) != 1) return false;

  stm = side == "b" ? BLACK : WHITE;
  castling = 0;
  chess960 = g_chess960;
  for (int i = 0; i < 4; i++) castle_rook[i] = NO_SQ;
  for (const char c : rights) {
    int color, file = -1;
    bool king_side;
    if (c == 'K') color = WHITE, king_side = true;
    else if (c == 'Q') color = WHITE, king_side = false;
    else if (c == 'k') color = BLACK, king_side = true;
    else if (c == 'q') color = BLACK, king_side = false;
    else if (c >= 'A' && c <= 'H') color = WHITE, file = c - 'A', king_side = false;
    else if (c >= 'a' && c <= 'h') color = BLACK, file = c - 'a', king_side = false;
    else continue;
    if (file >= 0) chess960 = true;  // Shredder-FEN rights
    const int back = color == WHITE ? 0 : 7;
    const int ksq = king_sq(color);
    if (rank_of(ksq) != back) continue;  // castling needs king and rook on the back rank
    int rsq = NO_SQ;
    if (file >= 0) {
      const int sq = make_sq(file, back);
      if (board[sq] == make_piece(color, ROOK)) rsq = sq;
    } else if (!chess960) {
      // Standard chess: only the corner rooks can castle, with the king on the e-file.
      if (file_of(ksq) != 4) continue;
      const int sq = make_sq(king_side ? 7 : 0, back);
      if (board[sq] == make_piece(color, ROOK)) rsq = sq;
    } else {
      // X-FEN: K/Q name the outermost rook on that side of the king.
      for (int f = 0; f < 8; f++) {
        const int sq = make_sq(f, back);
        if (board[sq] != make_piece(color, ROOK)) continue;
        if (king_side ? f > file_of(ksq) : f < file_of(ksq)) {
          if (rsq == NO_SQ || (king_side ? f > file_of(rsq) : f < file_of(rsq))) rsq = sq;
        }
      }
    }
    if (rsq == NO_SQ) continue;
    king_side = file_of(rsq) > file_of(ksq);
    const int idx = (color == WHITE ? 0 : 2) + (king_side ? 0 : 1);
    castling |= 1 << idx;
    castle_rook[idx] = rsq;
  }

  if (ep_text.size() == 2 && ep_text[0] >= 'a' && ep_text[0] <= 'h' && (ep_text[1] == '3' || ep_text[1] == '6')) {
    const int sq = make_sq(ep_text[0] - 'a', ep_text[1] - '1');
    if (PAWN_ATTACKS[stm ^ 1][sq] & pcs[stm][PAWN]) ep = sq;
  }
  key ^= zobrist::castle[castling];
  if (ep != NO_SQ) key ^= zobrist::ep[file_of(ep)];
  if (stm == BLACK) key ^= zobrist::side;
  return true;
}

std::string Position::fen() const {
  std::string out;
  for (int r = 7; r >= 0; r--) {
    int empty = 0;
    for (int f = 0; f < 8; f++) {
      const int p = board[make_sq(f, r)];
      if (p == NO_PIECE) {
        empty++;
        continue;
      }
      if (empty) out += char('0' + empty);
      empty = 0;
      out += PIECE_CHARS[p];
    }
    if (empty) out += char('0' + empty);
    if (r) out += '/';
  }
  out += stm == WHITE ? " w " : " b ";
  if (!castling) out += '-';
  for (int i = 0; i < 4; i++) {
    if (!(castling & (1 << i))) continue;
    if (chess960) {
      const char f = char('a' + file_of(castle_rook[i]));
      out += i < 2 ? char(std::toupper(static_cast<unsigned char>(f))) : f;
    } else {
      out += "KQkq"[i];
    }
  }
  out += ' ';
  out += ep == NO_SQ ? "-" : square_name(ep);
  out += ' ' + std::to_string(halfmove) + ' ' + std::to_string(fullmove);
  return out;
}

bool Position::attacked(int sq, int by) const {
  if (PAWN_ATTACKS[by ^ 1][sq] & pcs[by][PAWN]) return true;
  if (KNIGHT_ATTACKS[sq] & pcs[by][KNIGHT]) return true;
  if (KING_ATTACKS[sq] & pcs[by][KING]) return true;
  const u64 diagonal = pcs[by][BISHOP] | pcs[by][QUEEN];
  if (diagonal && (bishop_attacks(sq, all) & diagonal)) return true;
  const u64 straight = pcs[by][ROOK] | pcs[by][QUEEN];
  return straight && (rook_attacks(sq, all) & straight);
}

u64 Position::attackers_to(int sq, u64 occupied) const {
  const u64 diagonal = pcs[WHITE][BISHOP] | pcs[BLACK][BISHOP] | pcs[WHITE][QUEEN] | pcs[BLACK][QUEEN];
  const u64 straight = pcs[WHITE][ROOK] | pcs[BLACK][ROOK] | pcs[WHITE][QUEEN] | pcs[BLACK][QUEEN];
  return (PAWN_ATTACKS[BLACK][sq] & pcs[WHITE][PAWN]) | (PAWN_ATTACKS[WHITE][sq] & pcs[BLACK][PAWN]) |
         (KNIGHT_ATTACKS[sq] & (pcs[WHITE][KNIGHT] | pcs[BLACK][KNIGHT])) |
         (bishop_attacks(sq, occupied) & diagonal) | (rook_attacks(sq, occupied) & straight) |
         (KING_ATTACKS[sq] & (pcs[WHITE][KING] | pcs[BLACK][KING]));
}

bool Position::insufficient_material() const {
  if (pcs[WHITE][PAWN] | pcs[BLACK][PAWN] | pcs[WHITE][ROOK] | pcs[BLACK][ROOK] | pcs[WHITE][QUEEN] | pcs[BLACK][QUEEN])
    return false;
  return popcount(pcs[WHITE][KNIGHT] | pcs[BLACK][KNIGHT] | pcs[WHITE][BISHOP] | pcs[BLACK][BISHOP]) <= 1;
}

void Position::gen_moves(MoveList& list, bool noisy_only) const {
  const int us = stm, them = us ^ 1;
  const u64 enemy = occ[them];
  const u64 targets = noisy_only ? enemy : ~occ[us];
  const int up = us == WHITE ? 8 : -8;
  const u64 last_rank = us == WHITE ? RANK_8_BB : RANK_1_BB;
  const u64 start_rank = us == WHITE ? (RANK_1_BB << 8) : (RANK_1_BB << 48);

  auto add_promotions = [&](int from, int to) {
    list.add(make_move(from, to, MF_PROMO, QUEEN));
    if (noisy_only) return;
    list.add(make_move(from, to, MF_PROMO, ROOK));
    list.add(make_move(from, to, MF_PROMO, BISHOP));
    list.add(make_move(from, to, MF_PROMO, KNIGHT));
  };

  for (u64 pawns = pcs[us][PAWN]; pawns;) {
    const int from = pop_lsb(pawns);
    const int to = from + up;
    if (!(all & bb(to))) {
      if (bb(to) & last_rank) {
        add_promotions(from, to);
      } else if (!noisy_only) {
        list.add(make_move(from, to));
        if ((bb(from) & start_rank) && !(all & bb(to + up))) list.add(make_move(from, to + up));
      }
    }
    for (u64 caps = PAWN_ATTACKS[us][from] & enemy; caps;) {
      const int target = pop_lsb(caps);
      if (bb(target) & last_rank)
        add_promotions(from, target);
      else
        list.add(make_move(from, target));
    }
    if (ep != NO_SQ && (PAWN_ATTACKS[us][from] & bb(ep))) list.add(make_move(from, ep, MF_EP));
  }

  for (u64 b = pcs[us][KNIGHT]; b;) {
    const int from = pop_lsb(b);
    for (u64 t = KNIGHT_ATTACKS[from] & targets; t;) list.add(make_move(from, pop_lsb(t)));
  }
  for (u64 b = pcs[us][BISHOP]; b;) {
    const int from = pop_lsb(b);
    for (u64 t = bishop_attacks(from, all) & targets; t;) list.add(make_move(from, pop_lsb(t)));
  }
  for (u64 b = pcs[us][ROOK]; b;) {
    const int from = pop_lsb(b);
    for (u64 t = rook_attacks(from, all) & targets; t;) list.add(make_move(from, pop_lsb(t)));
  }
  for (u64 b = pcs[us][QUEEN]; b;) {
    const int from = pop_lsb(b);
    for (u64 t = queen_attacks(from, all) & targets; t;) list.add(make_move(from, pop_lsb(t)));
  }
  const int king = king_sq(us);
  for (u64 t = KING_ATTACKS[king] & targets; t;) list.add(make_move(king, pop_lsb(t)));

  if (noisy_only || !castling) return;
  const int ksq = king_sq(us);
  const int back = us == WHITE ? 0 : 7;
  if (rank_of(ksq) != back) return;
  for (int idx = 0; idx < 4; idx++) {
    if (!(castling & (1 << idx)) || (idx < 2 ? WHITE : BLACK) != us) continue;
    const int rfrom = castle_rook[idx];
    if (board[rfrom] != make_piece(us, ROOK)) continue;
    const bool kingside = file_of(rfrom) > file_of(ksq);
    const int kto = make_sq(kingside ? 6 : 2, back);
    const int rto = make_sq(kingside ? 5 : 3, back);
    // Everything on the king and rook paths (destinations included) must be vacant,
    // except the castling king and rook themselves.
    const u64 king_path = between_rank(ksq, kto) | bb(kto);
    const u64 rook_path = between_rank(rfrom, rto) | bb(rto);
    if ((all ^ bb(ksq) ^ bb(rfrom)) & (king_path | rook_path)) continue;
    // The king may not start on, pass through, or land on an attacked square. The
    // origin and transit squares are checked with the king off the board so it cannot
    // shield itself; the destination is checked in the post-castling occupancy.
    bool attacked_path = false;
    const u64 occ_no_king = all ^ bb(ksq);
    for (u64 zone = between_rank(ksq, kto) | bb(ksq); zone;) {
      if (attackers_to(pop_lsb(zone), occ_no_king) & occ[them]) {
        attacked_path = true;
        break;
      }
    }
    if (attacked_path || (attackers_to(kto, all ^ bb(ksq) ^ bb(rfrom)) & occ[them])) continue;
    list.add(make_move(ksq, chess960 ? rfrom : kto, MF_CASTLE));
  }
}

bool Position::make(Move m, Position& next) const {
  next = *this;
  const int from = move_from(m), to = move_to(m), flag = move_flag(m);
  const int us = stm, them = us ^ 1;
  const int piece = board[from];
  DirtyPieces& dirty = next.dirty;
  dirty.n = 0;
  next.halfmove++;
  if (ep != NO_SQ) {
    next.key ^= zobrist::ep[file_of(ep)];
    next.ep = NO_SQ;
  }

  if (flag == MF_EP) {
    const int cap_sq = to + (us == WHITE ? -8 : 8);
    const int captured = make_piece(them, PAWN);
    next.remove(captured, cap_sq);
    dirty.add(captured, cap_sq, NO_SQ);
    next.halfmove = 0;
  } else if (flag != MF_CASTLE && board[to] != NO_PIECE) {
    const int captured = board[to];
    next.remove(captured, to);
    dirty.add(captured, to, NO_SQ);
    next.halfmove = 0;
  }

  if (flag == MF_PROMO) {
    const int promoted = make_piece(us, move_promo(m));
    next.remove(piece, from);
    next.put(promoted, to);
    dirty.add(piece, from, NO_SQ);
    dirty.add(promoted, NO_SQ, to);
    next.halfmove = 0;
  } else if (flag == MF_CASTLE) {
    const int rook = make_piece(us, ROOK);
    const int back = rank_of(from);
    int king_to, rook_from, rook_to;
    if (chess960) {
      rook_from = to;  // 960 encoding: the move ends on the rook's square
      const bool kingside = file_of(to) > file_of(from);
      king_to = make_sq(kingside ? 6 : 2, back);
      rook_to = make_sq(kingside ? 5 : 3, back);
    } else {
      rook_from = to > from ? castle_rook[us == WHITE ? 0 : 2] : castle_rook[us == WHITE ? 1 : 3];
      king_to = to;
      rook_to = to > from ? to - 1 : to + 1;
    }
    // The king can land on the rook's origin square and the rook on the king's, so
    // clear both first and then place them; a naive sequential move would erase one.
    next.remove(piece, from);
    next.remove(rook, rook_from);
    next.put(piece, king_to);
    if (king_to != from) dirty.add(piece, from, king_to);
    next.put(rook, rook_to);
    if (rook_to != rook_from) dirty.add(rook, rook_from, rook_to);
  } else {
    next.move_piece(piece, from, to);
    dirty.add(piece, from, to);
    if (type_of(piece) == PAWN) {
      next.halfmove = 0;
      if (to - from == 16 || from - to == 16) {
        const int ep_sq = (from + to) / 2;
        if (PAWN_ATTACKS[us][ep_sq] & pcs[them][PAWN]) {
          next.ep = ep_sq;
          next.key ^= zobrist::ep[file_of(ep_sq)];
        }
      }
    }
  }

  int rights = castling;
  const auto clear_rook_right = [&](int sq) {
    for (int i = 0; i < 4; i++)
      if (castle_rook[i] == sq) rights &= ~(1 << i);
  };
  if (type_of(piece) == KING) rights &= us == WHITE ? ~3 : ~12;
  else if (type_of(piece) == ROOK) clear_rook_right(from);
  if (flag != MF_CASTLE && board[to] != NO_PIECE && type_of(board[to]) == ROOK) clear_rook_right(to);
  if (rights != castling) {
    next.key ^= zobrist::castle[castling] ^ zobrist::castle[rights];
    next.castling = rights;
  }
  next.stm = them;
  next.key ^= zobrist::side;
  if (us == BLACK) next.fullmove++;
  return !next.attacked(next.king_sq(us), them);
}

void Position::make_null(Position& next) const {
  next = *this;
  next.dirty.n = 0;
  if (ep != NO_SQ) {
    next.key ^= zobrist::ep[file_of(ep)];
    next.ep = NO_SQ;
  }
  next.stm ^= 1;
  next.key ^= zobrist::side;
  next.halfmove++;
}

bool Position::see_ge(Move m, int threshold) const {
  if (move_flag(m) != MF_NORMAL) return 0 >= threshold;
  const int from = move_from(m), to = move_to(m);
  int swap = see_value(board[to]) - threshold;
  if (swap < 0) return false;
  swap = see_value(board[from]) - swap;
  if (swap <= 0) return true;

  u64 occupied = all ^ bb(from) ^ bb(to);
  int side = color_of(board[from]);
  u64 attackers = attackers_to(to, occupied);
  const u64 diagonal = pcs[WHITE][BISHOP] | pcs[BLACK][BISHOP] | pcs[WHITE][QUEEN] | pcs[BLACK][QUEEN];
  const u64 straight = pcs[WHITE][ROOK] | pcs[BLACK][ROOK] | pcs[WHITE][QUEEN] | pcs[BLACK][QUEEN];
  int res = 1;
  while (true) {
    side ^= 1;
    attackers &= occupied;
    const u64 mine = attackers & occ[side];
    if (!mine) break;
    res ^= 1;
    u64 b;
    if ((b = mine & pcs[side][PAWN])) {
      if ((swap = SEE_VALUE[PAWN] - swap) < res) break;
      occupied ^= bb(lsb(b));
      attackers |= bishop_attacks(to, occupied) & diagonal;
    } else if ((b = mine & pcs[side][KNIGHT])) {
      if ((swap = SEE_VALUE[KNIGHT] - swap) < res) break;
      occupied ^= bb(lsb(b));
    } else if ((b = mine & pcs[side][BISHOP])) {
      if ((swap = SEE_VALUE[BISHOP] - swap) < res) break;
      occupied ^= bb(lsb(b));
      attackers |= bishop_attacks(to, occupied) & diagonal;
    } else if ((b = mine & pcs[side][ROOK])) {
      if ((swap = SEE_VALUE[ROOK] - swap) < res) break;
      occupied ^= bb(lsb(b));
      attackers |= rook_attacks(to, occupied) & straight;
    } else if ((b = mine & pcs[side][QUEEN])) {
      if ((swap = SEE_VALUE[QUEEN] - swap) < res) break;
      occupied ^= bb(lsb(b));
      attackers |= (bishop_attacks(to, occupied) & diagonal) | (rook_attacks(to, occupied) & straight);
    } else {
      return (attackers & ~occ[side]) ? res ^ 1 : res;
    }
  }
  return res != 0;
}

std::string square_name(int sq) { return {char('a' + file_of(sq)), char('1' + rank_of(sq))}; }

std::string move_to_uci(Move m) {
  if (m == NO_MOVE) return "0000";
  std::string out = square_name(move_from(m)) + square_name(move_to(m));
  if (move_flag(m) == MF_PROMO) out += "nbrq"[move_promo(m) - KNIGHT];
  return out;
}

Move parse_uci_move(const Position& pos, const std::string& text) {
  MoveList list;
  pos.gen_moves(list, false);
  Position next;
  for (int i = 0; i < list.size; i++)
    if (move_to_uci(list.moves[i]) == text && pos.make(list.moves[i], next)) return list.moves[i];
  return NO_MOVE;
}

int count_legal(const Position& pos) {
  MoveList list;
  pos.gen_moves(list, false);
  Position next;
  int n = 0;
  for (int i = 0; i < list.size; i++) n += pos.make(list.moves[i], next);
  return n;
}
