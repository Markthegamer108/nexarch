# v2 h1024 — the king-bucket features at Gen 4 inference cost

## Why

The v2 h4096 network (16 mirrored king buckets, 8 piece-count output buckets, hidden 4096) was the
first net to beat Gen 4 on the frozen 201,441-position set, but its 2.9× nps tax cost −157.7 Elo at
10+0.1. The h1024 net has the same features at Gen 4 inference cost.

| net | hidden | frozen loss | vs Gen 4 | nps |
|---|---:|---:|---:|---:|
| Gen 4 (v1, 768 features) | 1024 | 0.006508 | — | ~1.5M |
| v2 h4096, step 261k | 4096 | 0.006386 | −1.9% | ~0.65M |
| v2 h1024, step 144,409 | 1024 | **0.006402** | **−1.6%** | ~1.5M |

## Run

- Warm start: `warmstart/g4-v2-h1024-warm.pt` (Gen 4 in the 16/8 mirrored layout; the warm start
  scores 0.007096 because mirrored buckets average away Gen 4's left-right asymmetry).
- h1024, 16 input buckets mirrored, 8 output buckets, batch 8192, LR 2e-4, WDL 0.4, L40S.
- 35-minute cap, **step 144,409** (train loss 0.010987), final `.pt`/`.nnue` in
  `nexarch-g5v2-output:/h1024-2026-12-05/`.

## Frozen loss by phase (201,441 positions)

| net | overall | opening (n=66,740) | middlegame (n=117,805) | endgame (n=16,896) |
|---|---:|---:|---:|---:|
| Gen 4 | 0.006508 | 0.003064 | 0.007776 | 0.011277 |
| h1024 @ 75k | 0.006553 | 0.003144 | 0.007850 | 0.010971 |
| h1024 @ 125k | 0.006502 | 0.003097 | 0.007842 | 0.010601 |
| **h1024 @ 144k** | **0.006402** | **0.003044** | **0.007706** | **0.010575** |
| change | **−1.6%** | −0.7% | −0.9% | **−6.2%** |

The final 19k steps fixed the opening/middlegame regression that the 125k checkpoint still had;
the 144k net is better than Gen 4 in every phase. The large endgame gain matches the depth-12
puzzle deficit (pawn endgames 88.3% vs SF19's 100%, rook 86.4% vs 96.6%, zugzwang 83.3% vs 98.3%).

## Verification

- `nnuecheck 20`: 32,580 moves checked, all match (normal 31,544; promotion 996; en passant 9;
  castling 31; 27,254 king moves; 21,578 king-bucket changes; 3,443 mirror flips).
- Fixed-depth 12, 100 pairs vs Gen 4: **−6.9 Elo (95% −40.1..+26.1)**, 4% fewer nodes.
- 10+0.1, 100 pairs vs Gen 4: **−19.1 Elo (95% −48.7..+10.1)**, zero time forfeits,
  pentanomial `[2,32,46,15,5]`.

## Why it lost: the v2 net is not free at equal time

The match contradicts the "Gen 4 inference cost" assumption:

| side | mean ms/move | mean depth | mean nodes | nodes/ms |
|---|---:|---:|---:|---:|
| Gen 4 | 234.9 | 16.40 | 278,740 | 1,186 |
| h1024 v2 | 236.1 | 16.09 | 244,544 | 1,036 |

Same clock, ~13% lower nodes/ms and 0.31 plies less depth. The 16 mirrored king buckets make
the accumulator/refresh path more expensive in real games, which the single-position `bench`
NPS numbers did not show. The frozen-loss gain (−1.6%) is far too small to pay a 13% NPS tax,
so the net loses. This also explains the fixed-depth neutral result: at fixed depth the net is
slightly better, but at equal time the speed tax dominates.

**Status: rejected.** Gen 4 remains the default. The v2 feature direction is closed at both
h4096 and h1024; frozen loss alone is not a promotion criterion when inference cost differs.
Any future net must be benchmarked with in-game nodes/ms at equal time, not `bench` NPS.

