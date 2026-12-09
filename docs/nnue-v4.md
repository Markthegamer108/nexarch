# NXNN v4: a threat branch

NXNN v4 is NXNN v3 with the pawn-pair feature set replaced by **pawn and knight threats**. Everything else — the
narrow branch inside the accumulator, the file layout, the evaluation formula and the incremental update — is
shared with v3 (`docs/nnue-v3.md`); the only differences are the feature definition (`block_inputs = 648`) and
how the active feature set is maintained.

Like v3, a v4 network with a zeroed branch is bit-for-bit its v1/v2 piece part: same bench node count, same
evaluations. That is what makes the branch measurable.

## Features

A **threat** is (attacker piece, victim piece) where the attacker attacks the victim's square and the victim is
an enemy piece. Only pawns and knights are attackers:

> A slider threat costs a magic lookup on every square whose occupancy changes, and measured ~30% of NPS
> (`bench 14` at 70% of Gen 5). Almost all of that was the attack enumeration, not the weight math. Pawn and
> knight threats carry the positional signal the branch is for and cost almost nothing, so the 648-row format is
> kept fixed and the slider rows are never active.

Feature index for perspective `p` (White = 0) and square XOR `x = orient(p, state)`:

```
df = clamp(file(v ^ x) - file(a ^ x), -1, 1) + 1        # 0..2
dr = clamp(rank(v ^ x) - rank(a ^ x), -1, 1) + 1        # 0..2
index = (((colour(attacker) != p) * 6 + type(attacker)) * 6 + type(victim)) * 9 + df * 3 + dr
```

so the index is `2 (side) * 6 (attacker type) * 6 (victim type) * 9 (offset) = 648`. `type` is the v2 piece
type (pawn 0 … king 5), so the rows for bishop/rook/queen/king attackers exist in the file but are never active.
The offset is clamped to one step in each direction, which is exact for pawns (always adjacent) and gives the
knight its eight distinct relative squares.

Because squares are oriented like the piece features, the same threat is a different feature for the two sides
and the block is mirror-safe. Own and enemy attacker rows differ (`colour(attacker) != p`), so the network can
learn "my knight hits their rook" separately from "their knight hits my rook".

A normal position has 1–12 active threats per perspective (median 1–3 in Gen 5 self-play data, 0 in the opening
position); `THREAT_MAX = 128` is never reached.

## Evaluation

Identical to v3: the `P`-wide branch vector lives inside the accumulator, so evaluation only applies SCReLU and
the output dot product:

```
acc[p][i] = block_bias[i] + sum over active threats k of block_w[threat_k][i]
act[p][i] = clamp(acc[p][i], 0, QA)
eval      = finish(out_bias[b],
                   sum_p sum_i act[p][i]^2 * out_w[b][2H + p*P + i]
                 + sum_p sum_i clamp(piece_acc[p][i], 0, QA)^2 * out_w[b][p*H + i])
```

with the v2 `finish()` scaling. Half 0 is the side to move, half 1 the opponent — the same convention as the
piece features, so `us`/`them` in the trainer stay the side-to-move / opponent pair.

## Incremental evaluation

A pawn/knight threat pair can change for exactly two reasons:

1. the attacker moved — its attacks follow its square; or
2. the victim appeared or disappeared on a square (captured, promoted, or a piece moved onto/off it).

So the exact delta per move is:

- the **dirty pieces' own victim lists before and after the move** (`from` list removed, `to` list added), and
- for **every square whose occupancy changed**, the enemy pawns/knights attacking the piece now standing there in
  each position, **excluding attackers on dirty squares** (already counted above).

Pairs are perspective-independent, so the delta is collected once per move as
`ThreatChange {a, v, attacker, victim, sign}` and then indexed for each perspective with that perspective's `x`
(`threat_changes` / `threat_apply` in `engine/src/nnue.cpp`). No slider or magic work is involved, so the cost
is a few dozen popcounts per move.

`nnuecheck` covers the branch: the incremental result must equal a full `threat_active` refresh on random play
out of book (including captures, en passant, castling and promotions), with SIMD and scalar output agreeing.

## Measurements (`bench 14` = 2,113,294 nodes, pinned, CPU seconds)

| network | CPU s | relative NPS |
|---|---:|---:|
| Gen 5 (no branch) | 3.75 | 100% |
| v4 threats, P = 16 | 4.12 | 91% |
| v4 threats, P = 32 | 4.32 | 87% |
| v4 threats, P = 64 | 4.56 | 82% |

Gate 2 (>= 90%) is met at `P = 16`, the intended width for the M2 pilot. Full threats including sliders were
measured at ~70% and rejected (see above).

## File format

The v3 format with `version = 4` and `pp_inputs = 648`; every field name, width and order is unchanged
(`docs/nnue-v3.md`, **File format**). v1, v2 and v3 files load unchanged.

## Trainer

`trainer/train.py` supports the branch end to end:

```
--block threats --block-hidden 16        # v4; --block pawn-pairs is v3, --block none is v1/v2
--init-from GEN5.pt                      # warm start: piece part copied, branch seeded (see below)
```

Warm start must not leave the branch dead. Zeroing *both* the branch rows and its output columns would make the
branch's SCReLU activation `act = 0` and the output-column gradient `act² = 0`, so nothing would ever move. The
warm start therefore zeroes only the branch output columns (the branch then contributes exactly 0, so step 0 is
bit-for-bit the source net) and seeds the branch rows with `N(0, 0.05)`, the same as a fresh initialisation. That
gives the output columns a non-zero `act²` gradient immediately; the block rows start moving from the second
optimizer step (their gradient is proportional to the output columns, which are still ~0 at step 1). Verified by
autograd: at step 0 the branch output columns have 32 non-zero gradients and the block rows 0; after one step the
block rows have 513 non-zero gradients.

- `decode_threats(rec)` computes both halves of a batch of 32-byte records. It is vectorised: the piece bitboards
  are rebuilt per chunk, attack classes are enumerated by (class, attacker square) with NumPy bit tricks, and the
  perspective-dependent indices are computed once for the whole pair list. ~13 µs per record (100k records in
  1.3 s), ~5× the cost of the piece decode.
- `fen_threats(fen)` is the single-position version used by the export self-check and the parity test.
- `FeatureSet` carries `block_kind` / `block_inputs` / `block_hidden`; checkpoints store them in `nnue_config`
  (`[version, input_buckets, output_buckets, flags, block_inputs, block_hidden]`).
- `quantize`/`export`/`read_nnue` handle the extra arrays; a v1 or v2 checkpoint warm starts a v4 network by
  copying the piece weights and output columns, seeding the branch rows and zeroing only the branch output
  columns, so the untrained network evaluates exactly like the source and the branch can still learn.

Verified with `tools/nnue_parity.py --pt CHECKPOINT.pt --nnue NET.nnue --data ... --fens ...`:

- exported file == `quantize(checkpoint)` (all six arrays),
- the batch decoders agree with the FEN decoders (pieces, output bucket and threat indices) on every sampled
  record, and
- the trainer's integer evaluation equals the engine's `eval` **exactly** on every sampled position.

A random 128-hidden, 16-input-bucket, mirrored, 8-output-bucket v4 network passes 300/300 records (mixed side to
move) and 150/150 opening positions with `max |diff| = 0 cp`; a warm-started 1024-hidden net passes 400/400.

Two trainer bugs were found this way (both would silently have trained a different feature set than the engine
evaluates):

1. white pawns have piece code `0`, so an occupancy test written as `code != 0` dropped every white pawn;
2. the attack-class map treated every non-pawn as a knight, so kings, bishops, rooks and queens were enumerated as
   knight attackers.

A third, subtler issue was the half order: the branch's half 0 must be the **side to move**, not White, or every
black-to-move position is evaluated with the two halves swapped.

## Gate status

Engine (M2, part 1): done and verified. Trainer (M2, part 2): done and verified. The remaining M2 work is the
approved pilot training run (Gen 5 warm start, cloud only) and its screens: fixed-node screen vs Gen 5, then a
10+0.1 exact-LLR SPRT [0, 10] with zero time forfeits.
