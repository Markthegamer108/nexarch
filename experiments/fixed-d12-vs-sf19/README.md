# Nexarch vs Stockfish 19 at equal fixed depth 12

## Question

The 10+0.1 anchor is −240.8 Elo, and Nexarch reaches ~1.9 plies less than SF19 at equal time.
How much of the gap is depth, and how much is quality per depth? This match removes the clock:
both engines search to nominal depth 12, so only evaluation and selective-search quality differ.

## Setup

- Base: Stockfish 19, `EvalFile=nn-1a298aa575a0.nnue`, Threads 1, Hash 16, no limiters.
- Candidate: `engine/nexarch`, Gen 4 net, `Gambits=false`, Threads 1, Hash 16.
- Book `openings/uho-8mvs.epd`, paired colours, 100 fixed pairs, seed 20261223, concurrency 4.
- Same adjudication as all matches (both engines ≥ +1000 for four moves; 10-move near-zero draw rule).

## Result

**−209.9 Elo (95% −244.1..−179.0)**, pentanomial `[26,57,16,1,0]`, 200 games. No time forfeits
(there is no clock). Nexarch scored 23% per pair.

| side | mean depth | mean nodes/move | mean ms/move |
|---|---:|---:|---:|
| SF19 | 12.0 | 13,140 | 20.1 |
| Nexarch | 12.0 | 62,085 | 52.6 |

## Interpretation

At the same nominal depth, the engine is almost as far behind (−210) as it is at 10+0.1 (−241).
The 1.9-ply depth deficit at equal time is therefore worth only ~30 Elo; the rest of the gap is
quality per node. Two consequences:

1. **Buying depth is not the fix.** The h4096/v2 direction spent NPS to buy evaluation, and the
   search-selectivity experiments spent tactics to buy depth. Both failed because the baseline is
   far behind per node, not because it is a few plies short.
2. **The node counts are the symptom.** Nexarch needs 4.7x more nodes than SF19 to reach the same
   nominal depth. SF19's evaluation is accurate enough to prune and reduce aggressively; ours is
   not, so the same selectivity that works for SF19 loses strength here (measured: check-extension
   off −51, LMR 1.5x −119 at fixed depth).

The dominant gap is evaluation quality, with search selectivity a close second. A 1.6 MB net
trained on our data is not competitive with SF19's 98.5 MB net trained at far greater scale. Closing
this requires a much stronger network (and the compute to train it), not another scalar tweak.

## Caveat

Nominal depth is not identical effective depth: extensions and reductions differ between engines.
SF19 is more selective, so its nominal depth 12 may search fewer but better-chosen lines. That is
precisely the quality being measured, not a flaw in the comparison.
