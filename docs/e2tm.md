# E2-TM: time management decision

E2-TM (the time-management patch from `nexarch-search-investigation`, proposal
`experiments/e2tm/proposal/release.patch`) is included in the Gen 5 build. The full evidence is in
`/home/mark/projects/nexarch/experiments/REPORT-release-readiness-e2tm.md`; this note records the
decision and what changed.

## What it does

* Removes the fixed 3 s hard / 1.5 s soft cap on every search. The cap was the maximum, not a
  per-move timer, but it bound at longer controls and made `go infinite` stop after about a second.
* `go movetime N` now searches the full N (minus `Move Overhead`) instead of exiting early when
  the best move is stable.
* `go infinite` searches until `stop` (or `quit` / end of input) and only then sends `bestmove`.
* A bare `go` with no limits still stops at 3 s hard / 1.5 s soft, so old callers terminate.

## Evidence

| Test | Result |
|---|---|
| 60+0.6, 219 pairs, UHO book | **+25.4 Elo** (95% +9.4 .. +41.5), exact LLR 3.023, H1 accepted |
| 60+0.6, 357 pairs, balanced book (H0 −10) | **+1.9 Elo** (95% −7.3 .. +11.2), exact LLR 3.022, no regression |
| 10+0.1, earlier run | **−9.3 Elo** |
| 300+3 smoke, 30 pairs | 0 forfeits, every move inside its hard limit, longest move 53.2 s of a 214 s limit |

The 60+0.6 gain is the reason to include it. The 10+0.1 cost is small and is the price of not
throwing away time on long controls; the 300+3 run shows the clock handling is safe.

## Interaction with gambit mode

Gambit mode splits a finite budget between the normal search and the book search. In
`go infinite` there is no budget to split, so the normal search runs until `stop` and the engine
returns its normal best move; use a time or depth limit for a book search during analysis. A GUI
`stop` is honoured immediately in both modes.

## Verification in this tree

* `bench 12` = 895,517 and `bench 13` = 1,588,712, unchanged.
* `perft 5` = 4,865,609.
* `nnuecheck` matches all 327,802 moves on the Gen 4 net and the v2 net.
* `go movetime 1000` returns at about 1.1 s; `go infinite` with a book returns `bestmove` only
  after `stop` (2.2 s in the smoke test).
