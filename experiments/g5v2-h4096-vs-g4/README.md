# v2 h4096 (step 261k) vs Gen 4 at 10+0.1

The first v2 king-bucket network to beat Gen 4 on the frozen eval set.

| net | frozen loss | vs Gen 4 |
|---|---:|---:|
| Gen 4 (v1, 768 features, h1024) | 0.006508 | — |
| v2 h1024 warm start (mirrored) | 0.007096 | +9.0% |
| v2 h4096, step 261,514 | **0.006386** | **−1.9%** |

By phase (same 201,441-position frozen set):

| net | opening (n=66,740) | middlegame (n=117,805) | endgame (n=16,896) |
|---|---:|---:|---:|
| Gen 4 | 0.003064 | 0.007776 | 0.011277 |
| v2 h4096 step 261k | 0.003084 | 0.007710 | **0.010197** |
| change | +0.7% | −0.8% | **−9.6%** |

The v2 gain is an endgame gain: the 16 king buckets and 8 piece-count output buckets give the
network a phase-specific evaluation that Gen 4's single output layer cannot express. This is the
same weakness the depth-12 puzzle test found (pawn endgames 88% vs SF19's 100%, rook endgames 86%
vs 97%). A v2 net at h1024 would keep Gen 4's inference cost and target this directly.

The h4096 net is ~2.3x slower than Gen 4 (bench 12: ~648k vs ~1.5M nps), so this match asks whether
the eval gain survives the speed tax at equal time. Both arms are the same binary, `Gambits=false`,
Gen 4 on the base side and the v2 h4096 net on the candidate side, 40 fixed pairs, seed 20261212.

The h4096 run was stopped at step 261,514 (epoch 1) to stay within the remaining Modal credit.

## Result

40 fixed pairs, 80 games, **−157.7 Elo (95% −216.1..−106.6)**, no time forfeits.
Pentanomial `[9,18,11,2,0]`.

| side | net | mean depth | mean nodes/move | mean ms/move |
|---|---|---:|---:|---:|
| base | Gen 4 | 16.16 | 283,824 | 243.0 |
| cand | v2 h4096 | 13.77 | 104,385 | 257.8 |

The 2.9x NPS cost buys only ~20 Elo of evaluation and loses 2.4 plies, so the net is not
usable at equal time. The endgame gain is real but must be captured at h1024 inference cost
(see `../g5v2-h1024-justification.md` and the output-layer distillation experiment).
