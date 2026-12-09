# SF19 time-control matrix (bullet / blitz / classical)

The single "−240 Elo vs Stockfish 19" headline was at **`10+0.1` = 10 seconds + 0.1 s**, an STC/ultrafast
control — **not** blitz. `sprt_match.py` parses `B+I` as B *seconds* + I seconds and the PGN header confirms it
(`TimeControl "10.0+0.1"`). So before this directory existed, Trident had **no measurement at any Lichess-scale
time control**. This directory is that measurement.

All three use the same binary and net as the −240.8 anchor (`engine/nexarch-netpromo`, sha 82e2db45…;
`nets/trident-g5.nnue`, sha 47f66c85…) so the only variable is the clock. SF19 full strength:
`engines/bin/stockfish` + `nn-1a298aa575a0.nnue`, Threads 1, Hash 16. Book `openings/uho-8mvs.epd`,
seed 20261216, 40 fixed pairs, paired colours.

| TC | what it is | status |
|---|---|---|
| **bullet** `60+0` | 1+0 minutes (Lichess bullet) | **done** → `anchor-gen5-bullet60-vs-sf19-c4` |
| **blitz** `180+0` | 3+0 minutes (Lichess blitz) | **done** → `anchor-gen5-blitz180-vs-sf19-c4` |
| **classical** `40/15` | 40 moves in 15 min, clock reset every 40 own moves | running → `anchor-gen5-classical40-15-vs-sf19-c4` |

**Verdict so far: the "beat Stockfish 19 at bullet, blitz and classical" gate is lost.** Bullet and blitz
both measure about −190 to −200 Elo with tight CIs that exclude parity by a wide margin. Classical is the
only row left, and the trend across 10 s → 60 s → 180 s (−240.8 → −202.6 → −185.1) is a slow crawl, not a
crossing. Nothing in this matrix supports a Gen 5 release or the repo rename.

Fixed-node screens are useless here (they don't test the clock), so these are all timed games. Bullet runs on
the two P-cores (0–3, concurrency 2) because it has no increment and forfeits on slow E-cores — verified: 0
forfeits on P-cores vs 1-in-4 on E-cores. Blitz/classical have enough move budget for the E-cores.

## Commands

Bullet (60 s), P-cores only:
```
taskset -c 0-3 python experiments/match-tools/sprt_match.py \
  --base .../stockfish --base-opt Threads=1 --base-opt Hash=16 --base-opt EvalFile=.../nn-1a298aa575a0.nnue \
  --cand ./engine/nexarch-netpromo --cand-opt Threads=1 --cand-opt Hash=16 \
  --cand-opt EvalFile=nets/trident-g5.nnue --cand-opt Gambits=false \
  --net nets/trident-g5.nnue --book openings/uho-8mvs.epd \
  --tc 60+0 --max-pairs 40 --concurrency 2 --seed 20261216 --fixed --llr approx \
  --out experiments/anchor-gen5-bullet60-vs-sf19-c4
```

Blitz (180 s), E-cores 4–11, concurrency 4: same, `--tc 180+0 --concurrency 4`, `--out anchor-gen5-blitz180-vs-sf19-c4`.

Classical (`40/15`), all cores, concurrency 6, using the **trident copy** of the harness (it supports the
`M/T` moves-to-go format): same but `experiments/match-tools/sprt_match.py … --tc 40/15 --concurrency 6`,
`--out anchor-gen5-classical40-15-vs-sf19-c4`.

## Results (filled as they finish)

| TC | Elo vs SF19 (95% CI) | pentanomial | forfeits (Trident/SF) | mean depth T/SF | mean ms/move T/SF |
|---|---|---|---|---:|---:|
| bullet `60+0` | **−202.6 (−242.0…−167.5)** | [6,30,4,0,0] | 0 / 0 | 19.9 / 25.5 | 940 / 844 |
| blitz `180+0` | **−185.1 (−215.9…−156.7)** | [3,33,4,0,0] | 0 / 1 | 22.3 / 29.6 | 2507 / 2369 |
| classical `40/15` | **−133.6 (−309.2…+42.0)** 15/40 pairs, stopped | [0,11,4,0,0] | 0 / 0 | — | — |
| *(for reference)* `10+0.1` (10 s) | −240.8 (−292…−197) | [11,26,3,0,0] | 0 / 0 | 16.8 / 19.4 | 244 / 248 |

## Findings so far

- **Bullet `60+0` = −202.6 Elo.** Slightly better than the 10-second control (−240.8), confirming
  the gap shrinks with a real clock, but nowhere near parity. 0 forfeits in 80 games.
- **The depth gap widens with the real clock.** At 10 s SF was already deeper (19.4 vs 16.8). At
  bullet, Trident averages **19.9 plies vs SF 25.5** while burning **1.18 M nodes/move vs SF's
  0.67 M**. Trident searches ~1.75× the nodes to reach ~5–6 plies *less* depth. That is a
  selectivity/efficiency gap (pruning, LMR, aspiration, move ordering), not an NPS gap — the
  clearest target the 3-TC matrix has produced so far.
- Pattern to watch: if the gap keeps shrinking toward classical, the deficit is mostly
  time-management/search-efficiency at speed; if it stays ~−200 at classical too, it is eval/net
  strength and no amount of clock fixes it.

- **Blitz `180+0` = −185.1 Elo, 1 win / 39 draws / 40 losses in 80 games.** Slightly better than
  bullet, still nowhere near parity. The depth gap *widened* rather than shrank: 22.3 vs 29.6 plies
  (−7.3, bullet was −5.6) while still burning 1.58× the nodes. More time lets Stockfish pull further
  ahead, which points at search selectivity/scale rather than raw NPS.
- **The deficit is almost entirely with the black pieces.** As White Trident scored 19.0/40 (47.5%);
  as Black 1.5/40 (3.8%). Trident did not win a single game as Black in 40 attempts. The UHO-8 book
  gives White a large edge at this control (37 of 80 games were adjudicated "white wins"), so the
  useful read is: Trident holds a normal, book-aided White position but cannot defend from the
  start. Any fix should be checked against black-piece games separately.
- **One base time forfeit** (SF lost on time once). Strictly that means this run is not a
  zero-forfeit measurement. The forfeit is a Trident win, so removing it only makes the number worse
  for Trident; the verdict does not depend on it.
- Bookkeeping note: `cand_pair_score` in `pairs.jsonl` is already normalised to 0..1 per pair, so a
  pentanomial bin of 0.25 is one draw + one loss, not a 50% pair. Score % = mean(`cand_pair_score`);
  the 12.8%-style figures quoted earlier in this project were that field divided by two by mistake.
  The Elo values in the table were computed correctly.
- **Classical `40/15` stopped at 15/40 pairs: −133.6 Elo (−309.2…+42.0), score 31.7%, penta
  [0,11,4,0,0], 0 forfeits.** The gap narrowed from −202.6 (bullet) and −185.1 (blitz), so slower
  chess helps, but 11 of 15 pairs were 0.25 (draw + loss) and none were wins. To reach parity the
  remaining 25 pairs would have to score ~80%, which cannot happen from this distribution, so the
  run was stopped to free the cores for the Stockfish blunder audit. The gate stays failed; the row
  is an interim, not a completed 40-pair measurement.
