# Gen 4 vs full-strength Stockfish 19 at 10+0.1, concurrency 4

Fresh anchor for the final strength test. Same conditions as the intended headline run: both
engines at defaults with no limiters, UHO-8mvs book, paired colours, fixed 40 pairs, seed
20261216, concurrency 4 (the old anchor used concurrency 8 on the 12-thread host).

## Result

**−284.9 Elo (95% −337.2..−241.4)**, pentanomial `[14,26,0,0,0]`. Nexarch did not win or draw a
single pair (0/40). No time forfeits.

| side | mean depth | mean nodes/move | mean ms/move |
|---|---:|---:|---:|
| SF19 | 19.42 | 204,645 | 264.8 |
| Nexarch | 16.51 | 314,791 | 267.6 |

The old 20-pair anchor at concurrency 8 reported −240.8 with 8/40 game points. At concurrency 4
SF19 is stronger: its large network suffers less from sharing the 12 MB L3. The 40-pair number
above is the fair, reproducible baseline on this host.

## Meaning

- The practical gap is ~285 Elo, not ~240.
- SF19 reaches 2.9 plies more at the same clock, and uses fewer nodes per move despite the extra
  depth.
- Combined with the equal-depth match (−210 at depth 12), most of the gap is per-node quality,
  not search depth.

Any future candidate must be compared against this exact seed/condition set, not the old anchor.
