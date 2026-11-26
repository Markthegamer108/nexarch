# Gen 5 h2048 post-mortem

Written 2026-11-26. Every statement below is classified as one of:

- **Confirmed** — direct measurement in a preserved artifact, reproducible from the
  commands or files cited.
- **Likely** — supported by evidence, but not isolated by a controlled experiment.
- **Unverified** — hypothesis only; a named experiment is required before it can be
  treated as fact.

Nothing in this document changes the promotion status of the network. Gen 5 h2048 is
**not promoted**; Gen 4 remains the strongest validated network.

## 1. What was run

| Item | Value | Evidence |
|---|---|---|
| Candidate | `g5-a`, hidden 2048 | `kaggle-out/nexarch-train-g5-a/collected/run.log` |
| Start point | Gen 4 h1024 widened to h2048, weights only | `run.log`: "resumed from ... nexarch-g5-h2048-start.pt (weights only, no optimizer state)" |
| Data | 2,042,685,943 positions, 26 files | `train-g5-a.txt` |
| Epochs completed | 3 (2 full + 185,835 steps) | `train-g5-a.txt` |
| Steps / samples | 684,453 steps x 8,192 = 5.61B samples | `train-g5-a.txt` |
| LR | peak 6e-4, final 1.2e-5, cosine + 200-step warmup | `trainer/train.py` schedule, `train-g5-a.txt` |
| Loss | train 0.01099, val 0.00743 | `train-g5-a.txt` |
| Wall time | 37,020 s (617 min, over the 600-min budget by checkpoint time) | `train-g5-a.txt` |
| Integrity | `nnuecheck` 32,449 moves, all match | `train-g5-a.txt` |
| Frozen eval | 201,517 unseen positions, loss 0.006408 | `kaggle-out/nexarch-confirm-g5/unseen.json` |
| Gen 4 on same eval | loss 0.006507 | `kaggle-out/eval-g5-start-unseen.json` |
| Timed match | 400 games at 200 ms: +106 =143 -151, 44.4%, **-39 Elo (95% -67..-12)** | `kaggle-out/nexarch-confirm-g5/vs-g4.txt` |
| Node match | 400 games at 5,000 nodes: +161 =102 -137, 53.0%, **+21 Elo (95% -8..+51)** | `kaggle-out/nexarch-confirm-g5/vs-g4-nodes.txt` |
| Panel | 32 engines (Maia 1900 missing), 8 color-reversed pairs, 100 ms, 512 games per arm | `panel/results.json`, `panel/design.json` |

Reference, Gen 4 winner `g4-b` (`kaggle-out/nexarch-train-g4/train-g4-b.txt`):

| Item | Value |
|---|---|
| Data | 559,467,262 positions, 22 files |
| Epochs | 8 (273,112 steps x 16,384 = 4.48B samples) |
| LR | peak 1e-3, final 2e-5 |
| Val loss | 0.00956 |
| Unseen loss | 0.006507 |

The two validation splits are not comparable: `trainer/train.py` picks four random
65,536-position blocks from the file list of each run, and the Gen 5 file list is
different from Gen 4's. Only the frozen 201,517-position unseen set is comparable.
**Confirmed.**

## 2. Data composition and duplication

Composition of the 2,042,685,943 training positions (from
`data/eval/holdout-audit.json`):

| Source | Positions | Share |
|---|---|---|
| Lc0 T80 2024 Jan+Feb+Mar | 1,200,695,328 | 58.8% |
| Lichess fishnet-evals 2025-01 | 435,613,130 | 21.3% |
| Lichess evaluation database (20 shards) | 292,096,635 | 14.3% |
| Gen 3/4 self-play | 83,101,759 | 4.1% |
| Gen 3 graded core | 33,516,621 | 1.6% |

Cross-file duplication, measured on piece placement and side to move after colour
swap and rank reflection (`holdout-audit.json` key):

- 123,824,329 positions (6.06%) have a duplicate elsewhere in the training set.
- `fishnet-2025-01` alone contributes 61,836,220 duplicated rows (14.2% of that
  file). The T80 months contribute another 61,885,568 (5.2% of T80).
- The Gen 3 graded core and the Lichess shards also overlap the older sources.
- **Confirmed** as counts; the *effect* of these duplicates on strength is
  **unverified** (they are a minority of the corpus and no dedup ablation exists).

The holdout audit found 162,963 positions where the frozen eval set intersected
training data. Those positions were excluded before training; the frozen set is
201,517 positions and no training run has seen them. **Confirmed** by the audit
plus the eval-loss improvement direction (a leaked set would not show Gen 5 only
1.5% better).

## 3. Why the result is what it is

### 3.1 The optimizer state was lost at the start of the run — Confirmed

The run resumed from a widened checkpoint with no `.train.pt` sidecar, so AdamW
started from zero moments and the cosine restarted at its 6e-4 peak on an
already-trained network. The first part of the budget therefore re-converged
rather than improved. The same happened in Gen 4 (`start-b.pt` had no sidecar),
but Gen 4 started from a *smaller* network whose new columns were random, so a
high LR was appropriate there. Here it was not.

Magnitude: cannot be isolated from this run alone. **Unverified** until the h1024
ablation below runs with a matched LR. The evidence that it mattered: validation
loss at the start checkpoint (0.006507 unseen) and at the end (0.006408) differ by
only 1.5% after 5.6B samples.

### 3.2 The extra capacity did not buy strength per node — Confirmed as a bound

At equal nodes the candidate is +21 Elo with a 95% interval of -8..+51. The
experiment therefore rules out a gain larger than about +51 Elo, and is consistent
with zero. h2048 is not clearly better than h1024 per node.

### 3.3 The fixed-time loss is explained by inference cost — Confirmed as a bound

Local benchmark, same binary, same machine, three runs each, median reported:

| Net | Nodes at depth 10 | Median nps | Time per fixed depth |
|---|---|---|---|
| Gen 4 h1024 | 282,897 | 1,208,445 | 0.234 s |
| Gen 5 h2048 | 236,195 | 950,504 | 0.249 s |

The candidate is 21% slower per node but needs 16.5% fewer nodes at the same
depth, so it is only ~6% slower per fixed depth on this benchmark. In the timed
match the -39 Elo (95% -67..-12) is consistent with a 21% nps deficit under a
70-100 Elo-per-doubling assumption (-24 to -35 Elo). The timed loss is therefore
mostly or entirely a speed effect, not a knowledge regression. **Likely**
(assumption-based), bounded by the CI.

CPU benchmark node counts are deterministic here (`bench` depth 10), so the node
difference is real move-ordering improvement, not noise.

### 3.4 The panel could not have detected this size of gain — Confirmed

Pooled panel score: candidate 48W 96D 368L (18.75%) vs Gen 4 54W 76D 382L
(17.97%) over 512 games each. The difference is +0.78 percentage points, about
+5 Elo, with a conservative 95% interval of roughly +/-45 Elo. No opponent shows a
candidate interval entirely below zero. The panel was sized to catch a ~+200 Elo
jump, not a +20 Elo one. Using it to "confirm" or "reject" the h2048 candidate was
therefore the wrong resolution; the 400-game head-to-head is the sensitive test.
**Confirmed** by the arithmetic on `panel/results.json`.

### 3.5 The data added over Gen 4 was mostly the same distribution — Likely

Gen 4 used 559M positions (graded core, T80 Jan, Lichess). Gen 5 added T80 Feb/Mar
(964M) and fishnet 2025-01 (436M). T80 months are the same generator and time
control family; the model had already converged on that distribution. The unseen
loss gain of 1.5% relative is consistent with saturation rather than a bad model.
**Likely**; a controlled experiment (train on Gen 4 data for the same sample
budget, compare) would settle it.

### 3.6 Label noise and mixing were not measured — Unverified

The corpus mixes three label families: Lc0 visit counts converted to scores, Lichess
fishnet Stockfish scores, and self-play WDL mixtures (`--wdl 0.4`). No label-noise
estimate exists for any of them, and no ablation varies the WDL weight. This is the
largest unmeasured factor in the pipeline. It cannot be ruled out as the reason
more data did not help.

### 3.7 Search interaction was not varied — Unverified

Search parameters were identical in both arms, so the match measures evaluation
only. Whether the Gen 5 net would benefit from different pruning margins (a
stronger eval tolerates more aggressive pruning) was not tested.

### 3.8 h4096 was not evaluated — Confirmed

Only a 3,293-step probe exists (`kaggle-out/nexarch-probe2-g5/train-g5-b.txt`).
No strength claim can be made about h4096.

## 4. Prioritized corrective actions

**P0 — do not promote Gen 5 h2048.** Keep Gen 4 as the release network. The
candidate stays archived as an experiment.

**P1 — h1024 run on the same data, matched LR, before any architecture change.**
Hypothesis: the missing gain is a capacity/speed trade and an LR-restart artifact,
not a data ceiling. Test per-node and fixed-time strength against Gen 4. The run is
justified in `docs/justification-h1024.md`.

**P1 — persist the LR plan and scheduler state across resumes.** Without it every
"continue" run pays part of its budget re-warming, and a killed job cannot be
recovered exactly. Required for the recovery test in `tests/`.

**P2 — ingest-time dedup and source caps.** 6% exact duplicates, 14% inside
fishnet. Dedup before training and cap any single source at ~50% of the corpus.
Measure the effect with a matched pair of short runs.

**P2 — a shared validation split for every future generation.** The current
per-run random validation blocks make val loss non-comparable. Use the frozen
unseen set as the only cross-generation metric, and add a second fixed split
carved from training data (excluded from training) for early stopping.

**P3 — panel protocol change.** Either raise the game count to where a +20 Elo
effect is resolvable (about 11,000 games per arm) or use the panel only as a
sanity check against diverse styles, never as the promotion gate.

**P3 — label-noise study.** Sample 10k positions, relabel with a fixed strong
configuration (e.g. Stockfish 19 at 1s), compare with stored labels per source.
Report per-source bias and variance before adding more volume.

## 5. Reproduction

```
.venv/bin/python - <<'PY'
import json
d = json.load(open('panel/results.json'))
...
PY
printf 'setoption name EvalFile value nets/nexarch-g4.nnue\nbench\nquit\n' | ./engine/nexarch
printf 'setoption name EvalFile value kaggle-out/nexarch-confirm-g5/nexarch-g5.nnue\nbench\nquit\n' | ./engine/nexarch
```

The bench node counts (282,897 and 236,195) are deterministic for this binary; nps
varies with machine load, hence the three-run median above.
