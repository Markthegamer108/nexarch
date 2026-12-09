# Search selectivity: check extension and LMR scale

## Why

At equal time the engine reaches ~1.9 plies less than Stockfish 19 and uses ~1.65x more
nodes/move. Two search knobs can cut the tree substantially; the question is whether the lost
selectivity costs more tactics than the extra depth buys.

Both are UCI options on the experimental binary (defaults reproduce current play):

- `CheckExtension` (default true): every node whose side to move is in check gets `depth++`.
  Because a checking move creates an in-check child, every check in the main search extends.
  Perpetual-check lines can extend indefinitely (bounded only by MAX_PLY), which is the likely
  cause of the tree blow-up.
- `LMRScale` (default 100): percentage applied to the late-move reduction. 150 means every
  reduction is 1.5x larger before clamping.

## Fixed-depth tree size (`bench 12`, Gen 4 net)

`bench` previously ignored all search options (it built a fresh `Limits` and copied only depth);
that is fixed, so these numbers now reflect the options.

| LMRScale | CheckExtension | nodes | vs base |
|---:|---|---:|---:|
| 100 | true | 814,426 | — |
| 100 | false | 410,341 | −49.6% |
| 150 | true | 433,856 | −46.7% |
| 200 | true | 431,016 | −47.1% |

Check extension alone accounts for about half the tree. LMR 150 recovers nearly the same
reduction without touching checks. LMR 200 adds almost nothing over 150 (reductions clamp).

## Important caveat

`bench` is a fixed-depth node count, not a strength measurement. A smaller tree at the same
nominal depth means less search on the pruned lines. The h4096 precedent shows a bigger eval
can still lose at equal time when it costs nodes; the mirror image is that fewer nodes can win
even with a slightly weaker nominal depth.

## Protocol

All matches use the same binary on both sides, options as the only difference, Gen 4 net,
`Gambits=false`, UHO book, fixed length, concurrency 4.

1. **Puzzle screen**, 1,438 `puzzles-tune.tsv`, depth 12, 4 workers:
   - base (100/true), (100/false), (150/true), (125/true), (200/true).
   - A variant that loses more than ~1% solve rate is tactically suspect.
2. **Fixed-depth 12, 100 pairs**, base vs each viable variant, seeds 20261220+.
   - This isolates selectivity at equal nominal depth. A variant must not lose here by more
     than the noise floor (~±35 Elo at 100 pairs).
3. **10+0.1, 100 pairs** for any variant that survives (2). Equal time is the deciding test:
   a variant that is −10 Elo at fixed depth but reaches +0.5 ply at equal time can still win.
4. Promote only on an equal-time win with zero time forfeits; otherwise keep as a record.

## Expected outcomes

- CE off is the riskiest: it removes a tactical safety net. If it wins at equal time, replace it
  with a capped extension (e.g. at most N extensions per line) rather than disabling checks.
- LMR 125 is the conservative first try; 150 is the aggressive one.
- If all variants are neutral or worse, the node gap is structural (move ordering / pruning
  quality) and the next step is the audit's ranked queue, not more scalar tuning.

## Result

Both candidates were measured at fixed depth 12, 100 pairs, same binary, Gen 4 net, seed
20261220/21:

| variant | Elo vs base | 95% CI | mean nodes | vs base |
|---|---:|---|---:|---:|
| CheckExtension=false | **−50.7** | −79.5..−22.6 | 31,348 | −29% |
| LMRScale=150 | **−119.1** | −149.8..−90.2 | 31,877 | −34% |

Both lose far more at equal nominal depth than the extra depth can recover at equal time. A 30%
node cut is worth roughly +0.4 ply; at the engine's observed Elo-per-ply that is far below 50-120
Elo. No equal-time match was run.

## Why the scalar tuning failed

At depth 12 the engine's check extensions and reductions are carrying real tactical strength, not
just bloat. Removing them makes the search both shallower in forcing lines and weaker per node.
The h4096 result was the same trade in the other direction: more eval, fewer nodes, big loss.

The node gap to Stockfish is therefore not a scalar-threshold problem. It is move ordering,
pruning quality, and evaluation quality. Tuning one global multiplier cannot fix it.

### threat-aware quiet history (Gen 5)

The survey's threat-aware history idea: index the quiet-move history by whether the from and to squares are
attacked (`ThreatHistory` option; off by default, so the release tree is unchanged).

Fixed 100k nodes, 300 pairs, seed 20261243: **+23.5 Elo (95% +1.6..+45.7) at 170/300 pairs** when paused to
give the 8-worker SPSA the CPU. Promising; finish the screen after the tuner, then a 10+0.1 SPRT.

10+0.1 SPRT `[0, 10]`, exact LLR, seed 20261245 (`sprt-threat-history-g5/`): **H0 accepted** at 296 pairs,
**−15.9 Elo (95% −32.1..+0.4)**, pentanomial `[6, 91, 128, 66, 5]`, LLR −2.955. The candidate searched ~13% fewer
nodes per move (158.9k vs 182.3k, depth 15.75 vs 16.08): the attacked-square lookups per quiet move cost more
than the better ordering returns at equal time. One time forfeit (candidate). **Rejected**; `ThreatHistory`
stays off.

## Status

Rejected; `engine/nexarch` keeps the default policy. The options stay in the experimental source
only and should be removed or defaulted off before release. A SEE-gated check extension (extend
only checks where the checking piece is not profitably capturable) is the one remaining cheap
variant worth a fixed-depth screen, but its expected gain is small (+10 Elo at best) and it does
not address the main gap.

