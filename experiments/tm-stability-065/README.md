# Time management: stability early-stop 0.50 → 0.65

## Change

`engine/src/search.cpp`: after a completed iteration, the search stops at `soft_ms * scale`, where
`scale` was 0.5 once the best move had been stable for 6 depths. The candidate used 0.65, so a
stable move still gets a little more search before the early stop. The base formula
(`available/25 + 0.75*inc`) and the hard cap were unchanged.

## Result

100 fixed pairs, 200 games, 10+0.1, same binary except the scale, `Gambits=false`, Gen 4 net,
seed 20261213:

| side | mean ms/move | mean depth | time forfeits |
|---|---:|---:|---:|
| base (0.50) | 231.8 | 16.74 | 0 |
| cand (0.65) | 242.5 | 16.85 | 0 |

**−1.7 Elo (95% −27.9..+24.5)**, pentanomial `[3,21,50,26,0]`. Exactly neutral: the extra 4.6% of
clock buys 0.11 ply and no measurable strength, while consuming the small endgame reserve.

## Decision

Reverted to the v1 policy (0.50). `engine/nexarch-tm065` keeps the candidate binary only as a
record. The engine's remaining clock is not a strength reserve that can be spent for free; the
search's marginal depth at low time is not worth the flag risk.
