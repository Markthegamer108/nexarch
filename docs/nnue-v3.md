# NXNN v3: a pawn-pair branch

NXNN v3 adds sparse **pawn-pair** features to a v1/v2 network without touching the piece accumulator. The pairs
feed a narrow second feature layer whose SCReLU output is concatenated to the piece accumulator before the output
layer. With the branch zeroed the network is bit-for-bit the v2 function (same bench nodes), which makes the
change measurable and safe.

## Why a branch and not more accumulator rows

The first implementation appended the pair rows to the piece feature-transformer (`input_buckets * 768 + 1536`
rows). That works (`nnuecheck` all match) but costs too much: every pawn move updates ~16 rows of 1024 i16 per
perspective. Measured on `bench 14` (2,113,294 nodes, pinned, CPU seconds): ~3.8 s without the block, ~5.1 s with
it — about **71% of the original NPS**, before any strength is known. A pawn-pair block worth +0..+10 Elo cannot
pay that back, so the layout was abandoned.

Computing the branch from the position at every evaluation was the next attempt; it still cost 21–40% because the
per-node pair enumeration and sparse gathers dominate, not the width. The final layout keeps a `P`-wide branch
vector inside the accumulator (see **Incremental evaluation** below), so the expensive per-node work disappears
and only a short SCReLU + dot product remains. At `P = 16` this costs ~9% of NPS.

## Features

Pawn id, for pawn squares only (a2 = 8 … h7 = 55):

```
id = colour * 48 + (square - a2)        # 0..95
```

Two pawns form a pair when their files are equal or adjacent (`|file(a) - file(b)| <= 1`, any ranks 2..7, any
colours — an own pawn and an enemy pawn also pair). Each pair has one compact index, assigned by walking
`a = 0..95`, `b = a+1..95` and numbering the valid pairs in that order: **1,536 features**.

For a perspective `p` (White = 0, Black = 1) with king state `state` (bucket * 2 + mirrored, as in v2):

```
x      = orient(p, state)               # 56 for Black, ^7 when mirrored
ia     = (colour_a ^ p) * 48 + ((sq_a ^ x) - 8)
ib     = (colour_b ^ p) * 48 + ((sq_b ^ x) - 8)
index  = PP_TABLE[ia][ib]               # 0..1535
```

Consequences: own-pawn pairs and enemy-pawn pairs are different features, and the orientation makes the block
mirror-safe in the same way the piece features are. A normal position has 8–20 active pairs; the legal maximum is
below `PP_MAX = 128`.

## Evaluation

The `P`-wide branch vector is part of the accumulator, so evaluation only applies SCReLU and the output dot
product:

```
ppacc[p][i] = pp_bias[i] + sum over active pairs k of pp_weights[pair_k][i]     # maintained incrementally
act[p][i]   = clamp(ppacc[p][i], 0, QA)
eval        = finish(out_bias[b],
                     sum_p sum_i act[p][i]^2 * out_w[b][2H + p*P + i]
                   + sum_p sum_i clamp(acc[p][i], 0, QA)^2 * out_w[b][p*H + i])
```

with the v2 `finish()` scaling (`sum / QA + bias`, then `* SCALE / (QA * QB)`). The side to move's half comes
first in both blocks, so a v1 or v2 checkpoint can be warm-started by zeroing the pp weights, the pp bias and the
last `2 * P` output columns.

## Incremental evaluation

`Accumulator` carries `i32 pp[2][MAX_PP_HIDDEN]` (bias + the active pair rows for each perspective):

- A **non-pawn move** copies the branch vector unchanged.
- A **pawn move** subtracts the pairs that involved a changed pawn in the previous position and adds the pairs
  that involve one in the new position. `pp_pairs_changed` walks the changed squares upward so each pair is
  emitted once. The previous pawn bitboards are reconstructed from the move's dirty entries: every dirty pawn
  `from` square is restored into its own colour (this covers the moving pawn, a captured pawn and an en-passant
  capture), and a pawn's `to` square is removed from the mover's colour unconditionally (a captured pawn on `to`
  belongs to the other colour and is restored by its own entry).
- A **king-state change** (own king moved to another bucket or across the mirror line) refreshes the branch
  through `RefreshCache`, which keeps a branch vector and a piece set for every `(perspective, king state)` slot
  and applies the same set difference as the piece accumulator.

The per-node evaluation is then just the SCReLU of `P` values per perspective plus their weighted sum.

## File format

Little-endian, no padding. `P = pp_hidden`.

| field | type | notes |
|---|---|---|
| magic | `char[4]` | `NXNN` |
| version | `u32` | 3 |
| hidden | `u32` | H, multiple of 16, at most 4096 |
| input_buckets | `u32` | 1–32 |
| output_buckets | `u32` | 1 or 8 |
| flags | `u32` | bit 0 = mirror |
| pp_inputs | `u32` | 1536 |
| pp_hidden | `u32` | P, multiple of 16, at most 256 |
| layout | `u8[64]` | as v2 |
| ft_weights | `i16[input_buckets * 768][H]` | |
| ft_bias | `i16[H]` | |
| pp_weights | `i16[pp_inputs][P]` | feature-major |
| pp_bias | `i16[P]` | |
| out_weights | `i16[output_buckets][2H + 2P]` | within ±127 |
| out_bias | `i32[output_buckets]` | |

`pp_inputs` and `pp_hidden` are both zero or both non-zero. v1 and v2 files keep loading unchanged.

## Engine

- `nnue::Network` keeps the extra `pp_weights`, `pp_bias`, `pp_hidden`; `out_weights` gains `2P` columns.
- `pp_active` enumerates the active pairs for one perspective and king state (used for full refreshes);
  `pp_pairs_changed` enumerates only the pairs touching a changed pawn (used for incremental updates);
  `pp_sum` applies SCReLU to the accumulated branch and folds it into the output sum.
- The OpenCL path is skipped for v3 networks (it only knows the 2H piece sum).
- `nnuecheck` exercises the arithmetic: SIMD output vs scalar, and the incremental branch (including captured
  pawns, en passant and promotions) vs a full `pp_active` refresh. With a zeroed branch the accumulator check is
  exactly the v2 check.
- `bench 12` with a zeroed branch gives the same **643,392 nodes** as Gen 5, which is how "the branch does not
  change the function" is asserted.

## Measurements (this laptop, `bench 14` = 2,113,294 nodes, pinned, CPU seconds, interleaved repeats)

| network | CPU s | relative NPS |
|---|---:|---:|
| Gen 5 (no branch) | 3.82 | 100% |
| v3 incremental, pp_hidden 16 | 4.20 | 91% |
| v3 incremental, pp_hidden 32 | 4.33 | 88% |
| v3 incremental, pp_hidden 64 | 4.66 | 82% |

For comparison, the earlier per-evaluation branch cost 4.61 s at width 16 (79%) and 5.15 s at width 64 (71%).
The numbers were taken while two SPRTs and the Lichess bot were running; the ratio is stable across interleaved
repeats, the absolute values are not.

## Gate status

Gate 2 (>= 90% of Gen 5 NPS) is met at **pp_hidden = 16** (91%). That is the intended width for the M1 pilot:
the branch is cheap, the corpus/format are proven end to end, and the same machinery is reused by the larger
threat block in M2.

Two bugs were found and fixed while verifying the incremental branch, both now covered by `nnuecheck`:

1. `RefreshCache::reset` copied the `i16` pp bias as `i32` (out-of-bounds read, garbage initial values).
2. The previous-pawn-set reconstruction treated a captured pawn as if it were the mover's own pawn on the
   destination square, corrupting the pair difference after any capture.

Nothing is trained or promoted on this format yet. `trident-v3` (the binary) is a build-only target; default
networks, `engine/trident`, the bot's engine copy and every promoted net are untouched.

**Superseded by M2.** After the gate above was met, the owner chose to skip the pawn-pair pilot and go straight
to the threat block (`docs/nnue-v4.md`), which reuses this branch machinery and file format with
`version = 4` and `block_inputs = 648`. The v3 code stays in place and loads unchanged.
