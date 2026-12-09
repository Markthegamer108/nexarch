# Search v1 — ProbCut, pawn history, TT-PV, no halfmove eval taper

A/B of the pre-search binary (`a0a72a1c…`) against the first search bundle. Both arms use
Gen 4 (`a3f723e0…`), `Gambits=false`, 10+0.1, UHO-8mvs, 100 fixed pairs, seed 20261207,
concurrency 4.

## Changes

1. **ProbCut** at non-PV nodes, depth ≥ 4. A good capture (SEE ≥ 0) is first verified in
   quiescence at `beta + 200 − 60·improving`, then in a reduced search
   (`depth − 5` if improving, `depth − 3` otherwise). A fail-high returns a lower bound
   without searching the remaining moves.
2. **Pawn history** (8192 pawn-structure keys × 12 pieces × 64 squares, int16). It is added
   to quiet-move ordering and updated with the same bonus/malus as the main history. This
   gives quiet moves a structure-aware prior instead of relying only on from/to history.
3. **TT PV flag** packed into the high bit of the TT entry's depth byte. It feeds LMR
   (+1 ply on tt-PV nodes) and is stored for PV nodes. TT entry size is unchanged (10 bytes).
4. **Removed the halfmove-clock eval taper** `v·(200−halfmove)/200`. It shrank every
   evaluation by 10–25 % for most of a normal game, long before the fifty-move rule mattered.
   It also distorted pruning margins.

## Smoke test (fixed depth 10, 12 pairs)

Candidate +14.5 Elo (95 % −60.8 .. +91.1), 1,307 moves, 12.2k nodes/move vs
15.5k for the old build (−21 % nodes) and 11.3 ms vs 13.8 ms per move.
Small sample; only evidence that nothing is broken.

## Result

See `summary.json` and `MATCH.md` after the run.
