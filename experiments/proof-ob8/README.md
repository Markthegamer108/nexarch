# Proof run: Gen 4 + 8 output buckets, continued on the locally available data

Approved budget: ~$20 for one proof run. Spent: **$1.43** (L40S $1.14, CPU $0.22, memory $0.07) on the
second Modal account, whose $30 monthly credit was otherwise unused.

## Setup

- Architecture: v1 features (768 inputs, 1 input bucket, no mirroring), hidden 1024, 8 piece-count output
  buckets. Inference cost equals Gen 4's.
- Warm start `g4-ob8-warm.pt`: Gen 4 copied into the 8-bucket format; it reproduces Gen 4 exactly
  (`bench 12`: 814,426 nodes, identical to Gen 4).
- Data (uploaded to `trident-proof-input`, 16.26 GB, sizes verified byte for byte): the 24 Gen 5 corpus files
  that exist locally (20 Lichess evaluation files, graded g3, three self-play files) plus the 100M-position
  Stockfish-generated master-binpack pilot (ODbL). 508,172,651 positions. **Leela T80 (1.2B) and fishnet
  2025-01 (436M) were not available on this account.**
- 90,000 steps × 16,384, LR 2e-4 with 200-step warm-up and cosine decay to 2%, WDL 0.4; ~716k positions/s;
  34 minutes. Launcher: `trident-nnue/cloud/modal_proof_ob8.py`, run `proof-ob8-a`.
- Exports were bias-corrected per bucket with `net-diagnostics/finalize_net.py` (offsets of −21..+20 cp per
  bucket before correction, estimated on training-data positions only).

## Results

| net | on-distribution Spearman | MSE vs Gen 4 (95%) | frozen quant loss |
|---|---:|---|---:|
| Gen 4 | 0.8922 | — | 0.006650 |
| proof @30k (bias-fixed) | 0.8919 | −0.1% (−0.9..+0.6) | 0.006835 |
| proof @60k (bias-fixed) | 0.8954 | −1.8% (−2.6..−1.1) | 0.006772 |
| proof final (bias-fixed) | 0.8965 | **−3.1%** (−3.9..−2.4) | 0.006762 |

Fixed-node screen vs Gen 4: stopped at 34 pairs (−11.6 at 30 pairs, uninformative) to free the CPU for
the A/B networks below.

## Conclusion

Continuing Gen 4 on data it had mostly already seen gives only a small evaluation gain. The decisive
ingredient is the data that was missing here: see `../net-diagnostics/README.md`, section 4 — the two
Gen 4-sized networks trained on the *full* Gen 5 corpus in the earlier A/B (`ab-A`, `ab-B`) are −12.4% and
−12.8% on the same on-distribution measure, at Gen 4's inference cost, and had never been played.
