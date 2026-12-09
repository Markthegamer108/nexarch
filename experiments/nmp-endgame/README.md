# Null-move material floor in endgames

## Hypothesis

The depth-12 puzzle failures are concentrated in endgames and zugzwang. Null-move pruning is
unsound in low-material positions: giving the opponent a free move can *improve* their position
when they are in zugzwang, so the null-move score overestimates the real score and prunes the
winning line.

The engine's null move was allowed whenever the side to move had any non-pawn piece. This adds a
`NMPMinMaterial` UCI option (default 0): null move is skipped when the side to move's non-pawn
material is at or below the threshold (N=300, B=300, R=500, Q=900).

## Direct case

FEN `8/R6p/6p1/5b2/8/8/2p3PP/2k1K3 b - - 13 49` (Black to move, best `c1b2`):

| NMPMinMaterial | move | score | nodes |
|---:|---|---:|---:|
| 0 (old) | f5e4 | +245 | 46,875 |
| 600 | **c1b2** | **+539** | 58,169 |
| 900 | **c1b2** | **+539** | 58,359 |
| 1200 | c1b2 | +571 | 72,350 |

The old search takes the bishop move and throws away most of the win; the floor finds the quiet
king move. The cost is about 24% more nodes at the same depth.

## Full puzzle set (1,438 tune puzzles, depth 12)

| threshold | solved | rate |
|---:|---:|---:|
| 0 | 1,369 | 95.2% |
| 600 | **1,374** | **95.5%** |
| 900 | **1,374** | **95.5%** |
| 1200 | 1,370 | 95.3% |
| 1500 | 1,370 | 95.3% |

McNemar 0 vs 600: 7 A-only, 12 B-only, p=0.36 — not significant. Rook endgames +2, minor
endgames −2, zugzwang unchanged at 50/60. The fix is real on the zugzwang conversion above but
does not generalise to a broad puzzle gain, and the 24% node cost would cost about a third of a
ply at equal time.

## Status

Not promoted. A 10+0.1 match is the only way to decide whether the conversion gain beats the node
cost; run it only after the current match frees the CPU. The UCI option is experimental and should
be removed or defaulted off before any release.
