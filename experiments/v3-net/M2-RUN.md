# M2 pilot: Gen 5 + threat branch (NXNN v4)

Started 2026-12-06. Approved by the owner (L40S, ~$1.50). This is the first trained v4 network.

## Setup

| item | value |
|---|---|
| run id | `m2-2026-12-06` |
| Modal app | https://modal.com/apps/iphonetoredmagicuser/main/ap-IPqIK6p7JHLpxMAUDEHCdo |
| account | `iphonetoredmagicuser` (the first account's $30 free credit is used up) |
| GPU | L40S ($1.99/h), 15 ms/step measured |
| script | `cloud/modal_v4_threats.py` |
| geometry | Gen 5 exactly: hidden 1024, 1 input bucket, no mirror, 1 output bucket |
| branch | NXNN v4 threats, `P = 16`, pawn + knight attackers (648 inputs) |
| warm start | Gen 5 `ab-B.pt`: piece part copied, branch rows `N(0, 0.05)`, branch output columns 0 |
| data | the 24 usable `.bin` files under `trident-proof-input/gen5/` — **408,172,651 positions** |
| recipe | batch 8192, lr 2e-4 (Adam), WDL 0.4, stream 16M, 20 epochs max, 45-min budget |
| plan | 184,419 steps (4 epochs × 49,786), checkpoints every 20,000 steps |

The warm start is exact at step 0 (the branch's output columns are zero): the network evaluates exactly like
Gen 5 before the first optimizer step, so the screen measures what the branch learns, not a geometry change.

**Data caveat.** The secondary account does not have the 28-file Gen 5 corpus (68.6 GB) used for ab-B; it has a
14 GB subset: selfplay 2026-11-22/23/24, graded-g3-full, and 20 lichess shards. That is 408M positions — enough
for a fine-tune pilot, but it lacks the T80/fishnet mix, so the piece part can drift for reasons unrelated to the
branch. If the screen is ambiguous, the next run is a **control arm** (same data, same recipe, `--block none`) and/
or the full 28-file corpus on the first account.

## What "worked" looks like

1. Branch output columns become non-zero in the quantized export (the branch has crossed the 1/64 output step).
2. Fixed 100k-node screen vs Gen 5 (same `trident-v3` binary, different `EvalFile`) is positive; gate 3 is
   >= +20 Elo.
3. Then a 10+0.1 exact-LLR SPRT [0, 10] with zero time forfeits, and a bullet (1+0) and classical (40/15) sample.

## Status

- [x] Modal pilot launched (408M positions, warm start message correct)
- [x] ~~first 20k checkpoint~~ — **pilot died at the 60-min platform timeout before any export**; no artifacts
- [x] moved v4 to Kaggle: 26-file / 2.04B corpus, 2x T4, arm A control + arm B threats (`kaggle/train-v4-ab.sh`)
- [ ] Kaggle arms finish → `kaggle/screen-v4.sh` (branch alive, then fixed-node screens)
- [ ] promotion gate (below) → timed 10+0.1 SPRT → bullet / classical samples

## Screen and match commands

Export an intermediate checkpoint (the trainer also writes the `.nnue` at each epoch end):

```
python tools/export_net.py --pt /out/m2-2026-12-06/g5-threats.pt --nnue nets/g5-threats.nnue
```

Quick directional fixed-node screen (Gen 5 vs the pilot, same `trident-v3` binary):

```
python tools/match.py --a ./engine/trident-v3 --a-opt EvalFile=nets/g5-threats.nnue \
  --b ./engine/trident-v3 --b-opt EvalFile=nets/trident-g5.nnue \
  --nodes 50000 --games 100 --concurrency 2 --book openings/uho-8mvs.epd
```

Gate 3 (100k nodes, 400 games, SPRT [0, 20]) and then the real timed anchors:

```
python tools/match.py --a ./engine/trident-v3 --a-opt EvalFile=nets/g5-threats.nnue \
  --b ./engine/trident-v3 --b-opt EvalFile=nets/trident-g5.nnue \
  --nodes 100000 --games 400 --concurrency 4 --sprt 0 20 --book openings/uho-8mvs.epd
```

For a gain, the three-time-control matrix against SF19 full strength is: **1+0 (bullet), 5+0 and 10+0.1
(blitz), 40/15 (classical)**, exact-LLR SPRT and zero time forfeits, using the anchor protocol
(`sprt_match.py --book openings/uho-8mvs.epd --fixed --concurrency 4 --seed 20261216`, SF19 with
`nn-1a298aa575a0.nnue`). 10+0.1 stays the fast regression; the other three are run after each adopted gain.


## Kaggle v4 A/B (the real run)

The Modal pilot above was killed at the 60-min function timeout before its first export, so v4 moved to Kaggle,
which has the full corpus already uploaded and 30 free GPU-hours per week.

- Kernel: `markthegamer108/nexarch-train-v4-ab` (private), launched by `kaggle/launch-train-v4-ab.sh --push`,
  script `kaggle/train-v4-ab.sh`, one session on 2x T4.
- **Arm A (control)**: Gen 5 warm start, no branch. Same data, recipe, steps. It absorbs data/recipe drift.
- **Arm B (threats)**: identical, plus `--block threats --block-hidden 16`.
- Corpus: the 26 pinned files = **2,042,685,943 positions** (graded-g3, t80 Jan/Feb/Mar, fishnet, lichess 0000-0019,
  selfplay 2026-11-22). Warm start: `ab-B.pt` (sha 74c70a9b…, private dataset `nexarch-ab-B-pt`).
- Recipe: 600,000 steps (2.4 epochs), batch 8192, lr 2e-4, WDL 0.4, `--stream 2000000`,
  `--decode-workers 2 --torch-threads 1` (v4 decodes to 640 B/position, so a 2M chunk is 1.28 GB and the
  prefetch window keeps each arm under ~4 GB). Snapshots at 150k/300k/450k, rolling checkpoint every 4k.
- Guard: each arm is wrapped in `timeout -k 60 37200`; if it fires, the script exports the last `.pt` with
  `tools/export_net.py` and runs `nnuecheck 100` anyway.

**Bug the self-test caught before launch:** the streaming loop indexed the block tensors directly
(`tr[2][idx]`) instead of `sel(tr[2], idx)`, so a v1/v2 net (arm A, and any non-branch run) crashed with
`TypeError: 'NoneType' object is not subscriptable`. Fixed in the training loop, the time-budget probe (which also
did `len(tr[3])` on a None) and the validation pass. `kaggle/train-v4-ab.sh` has a `V4_SELFTEST=1` local mode that
runs both arms end to end on CPU — it is worth running before every push.

## Pre-registered promotion gate (decided before seeing the result)

`kaggle/screen-v4.sh <collected>` runs these in order; the gate is fixed now so the verdict is not fitted to
whatever comes out:

1. **Correctness (hard fail):** `nnuecheck 100` on both nets reports `all match`. A mismatch means export/geometry
   bug, not a strength result.
2. **Branch alive (hard fail):** `net_diff b-vs-g5` shows mean |Δeval| over 300 FENs clearly above 0. The step-0
   warm start is exactly 0.00 cp, so any movement is learned. A dead branch (≈0) means the warm-start seeding or
   the output-column gradient is broken — stop and debug, do not "promote" it.
3. **The branch earns its keep (the experiment):** `B vs A` at 20k nodes, 60 games. Because A and B share data,
   steps and recipe, the only difference is the threat block. Pass = point estimate positive with the 95% CI not
   crossing 0; a wash or negative means the branch does not pay for its NPS cost.
4. **Beats what we ship (promotion gate):** `B vs g5` at 20k nodes, 60 games, positive with CI clear of 0. This is
   a *screen*, not a promotion — it only justifies spending the timed anchors.
5. **Context:** `A vs g5` (did extra training alone move the control?) — if A also beat g5, part of any B gain is
   just more steps, not the branch. Interpret 3 and 4 net of this.

Only after 1–4 pass: timed 10+0.1 exact-LLR SPRT [0, 10] vs Gen 5, zero time forfeits; then the
bullet / 5+0 / classical samples; and finally an SF19 anchor to update the −240.8 Elo baseline. **60-game screens
are coarse (≈±130 Elo at 50%); they reject disasters, they do not prove a gain** — the timed SPRT and the SF19
anchor are what count.

## Notes

- `tools/net_diff.py --a pilot.pt --b ab-B.pt` answers "did the branch learn anything": it prints branch output
  column/row stats and the mean |eval diff| over a FEN list. A step-0 warm start reports exactly **0.00 cp /
  branch DEAD** (verified), so any diff is learned signal, not geometry.
- `tools/nnue_parity.py` verifies the trainer and engine agree exactly (0 cp) for v4, so a screen result cannot be
  an export/formula artefact.
- **Modal pilot outcome:** cancelled at 60 min (platform function timeout). The 45-min `--time-budget` was inside
  the training loop; the overall Modal function timed out before the first export. No artifacts produced.
- Loader cost: threat decoding is ~8.3 us/position single-threaded, i.e. ~56 min/epoch for 408M positions. 4 epochs
  would need ~3.7 h — too long for the 60-min Modal function limit. The `--decode-workers` fix (3.6× on 4 cores)
  is required for any future Modal run, and it's in the trainer now.
- **Conclusion:** v4 training goes to **Kaggle** (30 GPU-hours free, 4 vCPUs, full 2.04B corpus already there).
- The engine binary that reads v4 nets is now `engine/trident` (rebuilt from `engine/src` with the v4 loader;
  `engine/trident-v3` is an older scratch build). Verified: it loads both `NXNN v4, hidden 1024, 648 threat
  inputs to 16` and `NXNN v1, hidden 1024`, and a step-0 v4 net vs Gen 5 plays **50.0%** at fixed nodes (the warm
  start is neutral in actual play, not just in eval numbers). The bot's OCI copy and `nets/trident-g5.nnue` are
  untouched; nothing is promoted until it beats Gen 5 and, later, SF19.
