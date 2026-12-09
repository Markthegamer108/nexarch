# v2 h1024 — first fair test of the king-bucket features at Gen 4 speed

## Why

The v2 h4096 network (16 mirrored king buckets, 8 piece-count output buckets, hidden 4096) is the
first network to beat Gen 4 on the frozen 201,441-position eval set:

| net | overall | opening | middlegame | endgame | nps |
|---|---:|---:|---:|---:|---:|
| Gen 4 (v1) | 0.006508 | 0.003064 | 0.007776 | 0.011277 | ~1.5M |
| v2 h4096, step 261k | **0.006386** | 0.003084 | 0.007710 | **0.010197** | ~0.65M |

The gain is an endgame gain (−9.6%), exactly matching the depth-12 puzzle result
(pawn endgames 88.3% vs SF19's 100%, rook endgames 86.4% vs 96.6%, zugzwang 83.3% vs 98.3%).
The h4096 speed tax is ~2.3x, so it cannot be promoted on eval alone. The h1024 v2 net has the
same feature set and output buckets at Gen 4's inference cost, so it isolates capacity from the
architecture.

## Run

- Warm start: `warmstart/g4-v2-h1024-warm.pt` (Gen 4 copied into the 16/8 layout, mirrored).
- h1024, 16 input buckets, mirrored, 8 output buckets, batch 8192, LR 2e-4, WDL 0.4.
- L40S, hard 35-minute cap (remaining Modal credit ~$1.87; no overage permitted).
- Output: `nexarch-g5v2-output:/h1024-2026-12-05/g5v2-h1024.nnue`.

## Success criteria

1. Frozen loss below Gen 4's 0.006508, ideally ≤0.00644 (≥1% relative).
2. `nnuecheck` all moves match.
3. At 10+0.1, 40 fixed pairs vs Gen 4: not slower, no time forfeits, point estimate ≥50%.
4. If the net is within the frozen-loss band but the timed match is flat, inspect the phase
   breakdown before deciding; do not promote on loss alone.
