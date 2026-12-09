# v1 features + 8 output buckets (zero-NPS phase calibration)

## Idea

Gen 4 is a v1 network: 768 inputs, hidden 1024, a single output layer. The v2 experiments showed
the largest eval gain is in endgames, but the 16 king-bucket feature transformer costs ~13% NPS
(25 MB weights against a 12 MB L3), which ate the gain.

Output buckets are cheap: the feature transformer is unchanged, and the output layer grows from
`[1, 2048]` to `[8, 2048]` (32 KB). The piece count selects the bucket
`min((pieces - 2) / 4, 7)`, so the net can calibrate opening/middlegame/endgame differently
without paying any inference cost.

The trainer's `warm_start` handles this exactly: a v1 checkpoint is copied into the 768-input
feature transformer and its single output layer is copied into all 8 buckets. The initial function
is *identical* to Gen 4, so any change is pure fine-tuning.

## Plan

1. Build the warm-start run:
   - `--hidden 1024 --input-buckets 1 --output-buckets 8`
   - `--init-from nexarch-g4.pt`
   - `--freeze-ft` first (only the 8 output heads learn), lr 5e-4, batch 8192, CPU.
   - Data: local bins under `projects/nexarch/data` and `~/.cache/nexarch-kds` (26 GB + 17 GB,
     not the 120 GB the audit estimated).
2. Validate:
   - `nnuecheck 20` on the exported `.nnue`.
   - Frozen loss on the 201,441-position set: it must stay at or below Gen 4's 0.006508.
   - Fixed-node screen, 300 pairs at 100k nodes, vs Gen 4. It must be non-negative; a real gain
     should also show +0.1 ply or better at equal nodes.
3. Only then a 10+0.1 SPRT [0, 10] confirmation.

## Expectations

The output layer can correct phase-specific scale/calibration, which the audit identified as a
real problem (Gen 5 nets drifted ~6-7% more inflated than Gen 4; scale alone cost 24 Elo at depth
12). It cannot add new piece-interaction knowledge; the feature transformer is fixed. Realistic
gain: +3..+10 Elo, possibly zero. It is the last free net idea that does not pay an NPS tax.

## Cost

Local CPU only. Frozen-FT training is a forward pass through the feature transformer plus a tiny
output backward; a few hours should cover tens of millions of positions. No Modal credit, no new
spend.

## Status

Trainer support added (`--freeze-ft`, output-only optimizer). Waiting for the timed bundle match
to finish before benchmarking CPU throughput, so the match is not disturbed.
