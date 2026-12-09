# Gambit default vs off — 60 pairs

Fixed-length paired match, 10+0.1, UHO-8mvs book, seed 20261206, concurrency 4. Same binary
(`a0a72a1c…`, combined NNUE v2 + gambit build), same Gen 4 net (`a3f723e0…`) and same CC0 + extras
book (`510976e4…`) as the 10-pair run. The only difference between the arms is the gambit selector:
off (`Gambits=false`) versus on (`Gambits=true`, `GambitAggression=70`, `GambitVariety=60`).

## Result

| | |
|---|---|
| Pairs / games | 60 / 120 |
| Pentanomial | `[0, 18, 27, 13, 2]` |
| Elo (candidate − baseline) | **−2.9** (95% −38.5 .. +32.6) |
| LLR | −0.241 (bounds ±2.944) |
| Time forfeits | 0 |
| Decision | fixed-length run; no SPRT stopping |

Per-engine means are identical (same binary): 226.5 ms/move, depth 16.8, 285k nodes/move.

Terminations: 47 adjudicated white wins, 2 adjudicated black wins, 45 threefold repetitions,
17 adjudicated draws, 7 insufficient material, 2 fifty-move draws. The opening set is
White-favourable, but every opening is played with colours reversed, so the pair score is balanced.

## Reading

The aggressive default does **not** cost measurable strength in this self-play control: the point
estimate is −2.9 Elo and the interval includes zero. The earlier 10-pair result (−70 Elo), the
invalid mixed-build 100-pair run, and its first 20 pairs (−35 Elo) were noise; the clean 60-pair
run supersedes them. Keep `Gambits=true`, `GambitAggression=70`, `GambitVariety=60`.

This is a strength-neutrality test of the selector, not evidence that gambits beat Stockfish 19.
The engine still has to be measured against SF19 with `Gambits=false` for the strength baseline.
