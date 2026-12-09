# SPSA tuning of the search constants

The audit's largest free item (expected +10..+40 Elo): tune the hand-set search constants together instead
of one at a time.

## Setup (run1-g5)

- Engine: `engine/trident-tune-pinned`, a `-DTRIDENT_TUNE` build of the current source (Gen 5 defaults plus
  the promoted search bundle: `CheckExtension=false`, `TtPvSign=-1`). It exposes the 19 constants of
  `TuneParams` as `T_*` UCI options; with their defaults it reproduces the release build exactly
  (`bench 12`: 643,392 nodes with Gen 5).
- Network: `nets/trident-g5.nnue`. Openings: `openings/uho-8mvs.epd` (8,533 positions, random per pair).
- Driver: `../match-tools/spsa.py`. One iteration = one game pair (colours swapped) between the "plus" and
  "minus" perturbations at **50,000 nodes per move**, `Threads=1`, `Hash=16`, `Gambits=false`.
- Schedule: 10,000 pairs, α = 0.602, γ = 0.101, A = 1,000, c_end = range/20 (at least 1), r_end = 0.002,
  8 workers, seed 20261240. State and per-pair log: `run1-g5/state.json`, `run1-g5/log.jsonl`.

The 19 parameters and their ranges are read from the engine (`option name T_* type spin`): aspiration window,
reverse futility margin, null-move eval divisor, ProbCut margin and improving bonus, late-move-pruning base,
futility base and slope, history-pruning threshold, SEE thresholds for quiets and captures, LMR base and
divisor, LMR history divisor, history-bonus slope/linear/maximum, singular margin, and the quiescence delta
margin.

## Progress

- 2026-12-05 20:15: paused at iteration 1,390 of 10,000 (state saved) to give the machine to a Stockfish 19
  anchor before the evening shutdown. Parameters had moved only slightly (largest: LmpBase 3.0 → 3.7,
  QsFutMargin 200 → 205, ProbCutMargin 200 → 204), as expected this early in the schedule.
- Resume with exactly the same command; `spsa.py` reads `run1-g5/state.json` and continues from the saved
  iteration (pairs in flight at the stop are simply replayed with fresh perturbations):

      python experiments/match-tools/spsa.py --engine ./engine/trident-tune-pinned \
        --net /home/mark/projects/trident/nets/trident-g5.nnue --book openings/uho-8mvs.epd \
        --nodes 50000 --pairs 10000 --workers 8 --seed 20261240 --out experiments/spsa/run1-g5

## Final values (iteration 10,000)

Rounded to the integer UCI options used in validation:

| option | default | tuned |
|---|---:|---:|
| T_AspDelta | 18 | 21 |
| T_RfpMargin | 80 | 81 |
| T_NmpEvalDiv | 200 | 198 |
| T_ProbCutMargin | 200 | 196 |
| T_ProbCutImproving | 60 | 58 |
| T_LmpBase | 3 | 4 |
| T_FutBase | 100 | 100 |
| T_FutMult | 100 | 101 |
| T_HistPrune | 4000 | 4107 |
| T_SeeQuiet | 50 | 49 |
| T_SeeCapture | 25 | 25 |
| T_LmrBase | 75 | 76 |
| T_LmrDiv | 225 | 202 |
| T_LmrHistDiv | 8192 | 7681 |
| T_HistBonusMult | 16 | 17 |
| T_HistBonusLin | 32 | 35 |
| T_HistBonusMax | 1800 | 1815 |
| T_SingularX10 | 10 | 10 |
| T_QsFutMargin | 200 | 230 |

The largest changes are LMR divisor (202), quiescence futility (230), aspiration (21), LMP base (4) and the
history bonus. Everything else moved by only a few percent — what a well-calibrated baseline should look like.

Validation: `validation-run1/`, 10+0.1 exact-LLR SPRT [0, 10], seed 20261244, 1,500-pair cap, base = tune
binary defaults, candidate = the table above. Adopt only if H1 is accepted with zero time forfeits.

## Validation

Fixed-node tuning at 50k nodes (about a quarter of a 10+0.1 search) can overfit, so tuned values are adopted
only if they win a 10+0.1 SPRT [0, 10] against the defaults with nothing else running.
