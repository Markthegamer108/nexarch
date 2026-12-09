# Final strength test protocol

> **TC units (corrected 2026-12-06).** `sprt_match.py` parses `--tc "B+I"` as **B seconds + I seconds**
> (`tc_ms = int(float(B)*1000)`), and WRITES the PGN header accordingly. So **everything labelled "10+0.1" in
> this repo's anchors is 10 SECONDS + 0.1 s** — an STC/ultrafast control, *not* Lichess blitz. Confirmed against
> the data: the Gen 5 anchor was 243 ms/move over ~59 moves ≈ a 10-second game, depth 16.8, and its PGN says
> `TimeControl "10.0+0.1"`. The real Lichess-scale matrix is **bullet = `60+0` (1 min), blitz = `180+0` (3 min),
> classical = `40/15`** (40 moves in 15 min, run with `experiments/match-tools/sprt_match.py --tc 40/15`, which
> resets each side's clock every 40 own moves). The old "blitz" label on the 10-second runs was an error.

## 1. Net promotion (local, in progress)

- Fixed depth 12, 100 pairs, h1024-144k vs Gen 4, seed 20261215, concurrency 4.
- If positive: 10+0.1, 100 pairs, same seed, concurrency 4.
- Promote only on an equal-time win with zero time forfeits. The frozen loss is evidence, not a
  promotion criterion (the h2048 precedent: better loss, −39 Elo at 200 ms).

## 2. Full-strength Stockfish 19 anchor

Both engines at their defaults, no strength limiters:

- SF19: `engines/bin/stockfish`, `EvalFile=engines/bin/nn-1a298aa575a0.nnue`, Threads 1, Hash 16.
- Nexarch: `engine/nexarch`, promoted net, `Gambits=false`, Threads 1, Hash 16.
- Book: `openings/uho-8mvs.epd`, paired colours, 10+0.1, **concurrency 4** (the old anchor used 8
  on a 12-thread host; 4 removes CPU oversubscription and is the fair comparison for both sides).
- 40 pairs, fresh seed 20261216, fixed length. Report Elo with 95% CI, time forfeits, mean
  depth/nodes/ms per move.

The previous Gen 4 anchor was −240.8 Elo (20 pairs, concurrency 8). A same-seed Gen 4 anchor at
concurrency 4 is needed if the headline number is compared directly; otherwise compare the new
net to Gen 4 in a direct 10+0.1 match, which is far more sensitive.

## 3. Maximum depth

"Maximum depth" has two meanings; both are covered:

1. **Maximum depth setting at a real time control.** The engine's internal cap is `MAX_PLY - 1 =
   127`; Stockfish's is 60. Neither is reached at 10+0.1, so the normal anchor already runs both at
   their maximum depth setting, limited only by the clock. A long-TC match (60+1 or 120+2, 10
   pairs) is the meaningful "full strength" version: both engines reach depth ~20-25 and the
   result is decided by evaluation and search quality, not by the 10-second clock.
2. **Literal fixed-depth search.** `go depth 60` from the opening is infeasible (hours to days per
   move). If a literal comparison is required, use a fixed set of endgame/middlegame positions
   with a generous wall-clock cap (e.g. 10 minutes per position), run `go depth 60` for SF19 and
   `go depth 127` for Nexarch, and compare the chosen moves and scores against a deep reference.
   This is a move-quality diagnostic, not a game match.

The long-TC match is the recommended headline: it is a real game test at full strength and does
not require an artificial depth cutoff.
