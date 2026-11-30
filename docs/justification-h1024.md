# h1024 Gen 5 experiment justification

Required by the master directive (experiment justification before any GPU launch).
The launch is **not** authorized by this document alone. It still needs the
mandatory blockers cleared: live quota verification, production tests passing, and
the final go/no-go decision.

## 1. Hypothesis

Training the proven h1024 architecture on the full 2.04B-position corpus for about
four epochs, starting from the Gen 4 h1024 weights with a low cosine peak, produces
a network that is stronger than Gen 4 at a fixed time control (200 ms/move) with a
95% interval that excludes zero.

The hypothesis is falsifiable: if the timed match is flat or negative, the value of
the current data path is not established and the programme pivots to data quality
(dedup, label noise, source balance) instead of more volume or width.

## 2. Motivating evidence

Classified per `docs/postmortem-g5-h2048.md`:

- h2048 is **not** stronger than h1024 per node: +21 Elo, 95% CI -8..+51
  (Confirmed bound). Capacity is not the demonstrated bottleneck.
- h2048 costs 21% nps at fixed depth (`bench` medians 950,504 vs 1,208,445) and
  lost 39 Elo at 200 ms (95% -67..-12). Fixed-time strength is what users feel.
- The unseen-loss gain from 3.65x more data was 1.5% relative (0.006408 vs
  0.006507). This is real but small, and h2048's speed penalty cancels it.
- Gen 5's optimizer state was lost at resume and the cosine restarted at 6e-4 on
  a trained net (Confirmed). The h1024 run uses a low peak matched to fine-tuning.

## 3. Design

| Variable | Value | Rationale |
|---|---|---|
| Architecture | `(768 -> 1024) x 2 -> 1`, SCReLU | Gen 4's proven net, same binary and nps |
| Start | `nexarch-g4.pt` (winner `g4-b`) | Isolates the effect of data and schedule |
| Candidates | A: LR 2e-4 (primary); B: LR 4e-4 only if A fails and quota remains | One-factor LR ablation; both cosine to 2% of peak, 200-step warmup |
| Optimizer | AdamW, no weight decay, grad clip via `model.clip()` | Unchanged from Gen 4 |
| Batch | 8,192 | Gen 4 used 16,384; halving it keeps h1024 within one T4's memory |
| Data | The same 26 files, 2,042,685,943 positions | Keeps the comparison to h2048 clean |
| Epochs cap | 8, time budget 600 min | Time budget is the binding constraint; expected ~4 epochs |
| WDL weight | 0.4 | Unchanged |
| Hardware | One Tesla T4; candidate B is launched only after A is evaluated | Quota safety; one full run at a time |
| Verification | `nnuecheck 100` on every candidate | Same gate as every generation |
| Selection | 150-game 200 ms gauntlet vs Gen 4, then `pick_best` | Strength, not loss, chooses the candidate |
| Primary test | 400 games at 200 ms vs Gen 4, seed 20261124 | Same protocol as Gen 4's confirmation |
| Secondary test | 400 games at 5,000 nodes, seed 20261125 | Separates knowledge from speed |
| Generalization | Frozen 201,517-position unseen set | Only cross-generation-comparable loss |
| Panel | 32 engines, 8 pairs, 100 ms | Sanity check against diverse styles only |

## 4. Controlled variables

Unchanged from Gen 4 and from the archived h2048 run: engine binary, search
parameters, opening book, match seeds, time control, WDL weight, data files,
export code, and the frozen eval set. Changed: hidden width (h2048 -> h1024), peak
LR (6e-4 -> 2e-4/4e-4), batch (8,192 stays). Epoch ordering is seeded per epoch and
is deterministic given the file list.

## 5. Expected measurable outcome

- Unseen loss: below 0.006507, ideally 0.00635 or lower (>= 2.4% relative).
- Timed match: +15 to +40 Elo vs Gen 4, 95% CI above zero. This is the
  experiment's success criterion.
- Node match: positive but not required; a negative result with a positive timed
  result would indicate a move-ordering regression worth investigating.
- Panel: no significant negative result; it is not expected to resolve a gain
  this size (see post-mortem 3.4).

## 6. Failure criteria

Stop and do not promote if any of:

1. Timed match score <= 50% (CI includes or is below zero), **and**
2. Unseen loss is not at least 1% relatively better than Gen 4.
3. `nnuecheck` mismatches on any candidate.
4. Any candidate is slower than Gen 4 at the same depth on the same machine by
   more than 2%.
5. The run cannot complete at least 1.5 epochs inside the budget.

On failure, the next experiment is a data-quality ablation, not a wider net and
not more of the same positions. The generation release bar itself (roughly +200
Elo over Gen 4 per README) is unaffected: clearing this experiment does not make
the result a releasable Gen 5.

## 7. Why this experiment and not the alternatives

- **h4096**: no evidence capacity helps (h2048 was flat per node); 2x the step cost
  and >30% nps loss would make the fixed-time result worse. Deferred until a
  per-node gain exists.
- **More data (fishpack32, 1.11B Stockfish-labelled positions)**: the marginal
  value of the last 1.5B positions was ~+21 Elo per node (not significant). Adding
  another same-family corpus before measuring label quality repeats the h2048
  mistake at 35.6 GB of transfer risk. Deferred pending a duplication audit
  against `fishnet-2025-01` and a label-quality study. Note the previously
  recorded fishpack32 size and SHA were wrong: the dataset is 35,576,086,528 bytes
  with SHA-256 `e7eed1a3...`, not a 15 GB prefix with `7603dd47...`.
- **Architecture change (factorized features, policy head)**: a larger, riskier
  change that cannot be evaluated without a clean data baseline. There is no
  evidence yet that features are the bottleneck; the flat h2048 result is equally
  explained by schedule and data quality.

## 8. Resource estimate

- GPU: one primary candidate at 600 min (10 h). Candidate B adds another 10 h and
  is launched only if A fails and at least 675 min remain. The weekly quota is
  30 h. The launcher refuses to start unless 675 min are free, so a partially
  available quota cannot strand a run.
- CPU: confirmation (400+400+150 games at 100-200 ms, 4 threads) about 3-4 h on a
  CPU kernel; panel about 1 h.
- Storage: no new local downloads. The run mounts existing Kaggle datasets.

## 9. Addendum 2026-11-30: h1024 runs as arm A of the Gen 5 A/B

The project owner decided to run h1024 as arm A of the Gen 5 A/B (`experiments/gen5-ab/`). Arm B is
identical except that it adds the 100M-position master-binpacks pilot (`experiments/GEN5-MB-PILOT-PLAN.md`).

- **Precedence:** where this section conflicts with §3, §6.5 or §8, this section applies. Everything else
  stands.
- **Authorization:** launching still needs explicit authorization.

| Item | As written above | For the A/B |
|---|---|---|
| Length | 8-epoch cap, 600-min budget, ~4 epochs expected | Exactly 750,000 steps at batch 8,192 (6.144B samples). That is ≈ 3.01 epochs of the 26 files for arm A and ≈ 2.87 epochs of 2,142,685,943 positions for arm B. The cosine spans exactly 750,000 steps (`--total-steps`), with the same 200-step warmup and 2% floor |
| Candidates | A: LR 2e-4; B: LR 4e-4 if A fails | LR 2e-4 only, no 4e-4 fallback. The second GPU runs the pilot arm instead |
| Hardware | One T4; B after A | One Kaggle session with two T4s, both arms started together: A on GPU 0, B on GPU 1 |
| Data | The 26 files | Unchanged for arm A: the 26 files pinned in `data/eval/holdout-audit.json`. The extra self-play sets (AWS 2026-11-23 and 2026-11-24) are not mounted |
| Snapshots | — | At 187,500 / 375,000 / 562,500 steps (25/50/75%), plus the final net. They feed the frozen validation curves and are not candidates |
| Selection | Gauntlet, then `pick_best` between the LR candidates | Nothing to select: each arm has one candidate, its 750,000-step net |
| Generalization set | The 201,517-position unseen set | `experiments/gen5-ab/eval/eval-g5-ab.bin`, which is the same set minus the 76 positions that also occur in the pilot: 201,441 positions, sha256 `b8441f46…`. Gen 4 must be re-scored on it, because 0.006507 was measured on the 201,517-position set |
| §6.5 (≥ 1.5 epochs) | — | An arm is complete only at step 750,000, as recorded in the kernel's `result.json`. If the step-8,000 projection exceeds 10.5 h, the kernel stops both arms (exit 3). Each keeps its last checkpoint and can be resumed with the same `--total-steps` |
| Quota | ≥ 675 min | ≥ 720 min (the 12 h session cap), checked by the launcher before push |
| Launcher | `kaggle/launch-train-g5-h1024.sh` | `kaggle/launch-train-g5-ab.sh`, a dry run by default, which runs `kaggle/train-g5-ab.sh`. The old launcher is not used for this run |
| Code | — | Pinned on branch `g5-ab` from release `0bc1f5d` (`experiments/gen5-ab/BRANCH-PLAN.md`). The launcher refuses `--push` unless `engine/` equals `0bc1f5d` |

**Unchanged:**
- the start, `nexarch-g4.pt` (sha256 `ee322678…`);
- the architecture, optimizer, WDL 0.4, batch 8,192 and `nnuecheck 100`;
- §3's primary and secondary tests, and §5–§6's criteria, for arm A against Gen 4. The unseen loss is read on
  `eval-g5-ab`.

Arm B is compared with arm A by the pilot plan's pre-registered match (its §7):
- 10+0.1, UHO openings, paired;
- SPRT H0 0 / H1 +10, α 0.05, β 0.20, capped at 12,000 games;
- the release binary.

**Resource estimate (replaces the GPU line in §8):**
- about 30 ms per step per T4 at batch 8,192, estimated from Gen 4's concurrent 2×T4 run (57–60 ms per
  16,384-sample step);
- so about 6.3 h of training and a 6.5–8.5 h session.
