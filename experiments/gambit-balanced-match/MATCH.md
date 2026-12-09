# Gambit default vs gambits off — 10-pair smoke match

Date: 2026-12-05. This is a short fixed-length run, not a strength claim. The purpose was to
check that the new default (`Gambits=true`, `GambitAggression=70`, `GambitVariety=60`, CC0+extras
book) does not forfeit on time or collapse, and to get a first honest number.

## Protocol

| Item | Value |
|---|---|
| Engines | same binary (`a0a72a1c…27440`) for both sides |
| Base | `Gambits=false` (exact normal play) |
| Candidate | `Gambits=true`, `GambitBook=books/gambits-cc0.book`, `GambitAggression=70`, `GambitVariety=60` |
| Net | Gen 4, `nexarch-g4.nnue` (`a3f723e0…d5f71`) |
| Openings | UHO 8-move book (`e4ccf929…f8428`) |
| Time control | 10+0.1, Threads 1, Hash 16 MB |
| Games | 10 pairs (20 games), fixed length, concurrency 4, seed 20261205 |
| Host | i5-1235U, 12 threads |

## Result

| | |
|---|---|
| Score | 5 wins, 5 draws, 0 losses for the candidate (pentanomial 0-2-5-3-0) |
| Elo | **+17.4** (95% **−58.5 .. +95.0**) |
| LLR | 0.084 (approximate), bounds ±2.944; no SPRT decision |
| Time forfeits | 0 base, 0 candidate |
| Mean time / move | base 229 ms, candidate 230 ms |
| Mean depth | base 17.0, candidate 17.0 |
| Terminations | 3 adjudicated draws, 12 threefold repetitions, 5 adjudicated wins |

The interval is far too wide to call this a gain. The useful facts are that the candidate used
the same time per move, reached the same depth, and had no forfeits; the 20-game score is
consistent with anything from a large loss to a large gain.

## Follow-up

A 100-pair run with the same build and options is recorded separately in
`../gambit-balanced-match-100/`; read that result, not this one, for an estimate.
