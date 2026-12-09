# Fixed-node diagnostic vs Stockfish 19 — 100 pairs

Temporary harness `/tmp/opencode/limit_match.py` (same pairing and adjudication as
`sprt_match.py`, but the per-move limit is `go nodes 50000`). Candidate is the combined
NNUE v2 + gambit build with `Gambits=false`; baseline is Stockfish 19 with its own net.

## Result

| | |
|---|---|
| Pairs / games | 100 / 200 |
| Pentanomial (candidate) | `[59, 37, 4, 0, 0]` |
| Elo (candidate − SF19) | **−358.8** (95% −414.0 .. −314.6) |
| Candidate wins / draws / losses | 2 / 49 / 149 |
| Time forfeits | 0 |

Reported means: candidate 43.9 ms/move, depth 12.3, 33.3k nodes; SF19 70.5 ms/move,
depth 16.5, 50.0k nodes.

## Important caveat: the node counts are not the same unit

Stockfish increments its node counter only in the main search, not in quiescence.
This engine counts every quiescence node too. In addition, this engine prints `info`
only after a completed iteration, so the last line before `bestmove` describes the
last completed depth (33.3k of the 50k actually consumed), while Stockfish's final
line is closer to the limit.

The −359 figure is therefore the honest result of "both engines get `go nodes 50000`",
but it is **not** a clean per-node efficiency measurement. Do not use it to claim a
4-ply search deficit. The equal-time anchor (−241 Elo for Gen 4 at 10+0.1) remains
the number that matters.

## What it does establish

- The deficit is not time management: the candidate used less wall time per move and
  still lost almost every game.
- The current search converts its node budget into far less depth than SF19. Search
  selectivity is a real target, independent of the node-unit caveat.
- Fixing node accounting is not free: changing `go nodes` to count only full-width
  nodes would match Stockfish's convention but changes every benchmark signature.
  Deferred; time-controlled matches are the right currency for strength work.
