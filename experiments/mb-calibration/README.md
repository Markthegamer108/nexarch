# SF19 calibration of the three proposed master-binpacks files

Date: 2026-11-29. **Calibration only. No acquisition, no A/B training, nothing committed.** The A/B pilot is
not approved; this directory exists so the label question can be decided before any GPU time is spent.

Files calibrated:
- `wrongIsRight_nodes5000pv2`
- `data_pv-2_diff-100_nodes-5000`
- `nodes5000pv2_UHO`

## Configuration (fixed and documented)

| item | value |
|---|---|
| engine | Stockfish 19, `engines/bin/stockfish` (sha256 `0f83d24cc46d2c66c60f16001af5444873bc112b7d028594513426894c12da19`) |
| search | `go nodes 20000`, 1 thread, 16 MB hash per worker |
| workers | 6 (one engine process each), `tools/grade.py` |
| positions per file | 10,000, sampled without replacement from the file's audit sample with seed `20261129` |
| grader config | `referee-sf19.json` (same role/engine shape as the T80 calibration) |
| output | `calib-<file>.sf19` (graded records) and `.meta.npz` (`key` = original record incl. label, `raw` = SF19 score from the side to move, mates ±30000) |

The samples are drawn from `mb-<file>.bin`, the audit's systematic sample (every 20th–28th position across
eight evenly spaced 4 MiB ranges). The labels are therefore exactly the labels a trainer would see, after our
`filter=1` (no in-check, capture or promotion positions).

## Commands

```bash
.venv/bin/python -I experiments/mb-calibration/select_samples.py \
    ~/.cache/nexarch-mb-audit/work experiments/mb-calibration 10000 20261129
bash experiments/mb-calibration/grade.sh
.venv/bin/python -I experiments/mb-calibration/analyze_calibration.py \
    experiments/mb-calibration experiments/mb-calibration/results.json \
    ~/.cache/nexarch-binpack/calib/t80-sf.bin.meta.npz nets/t80-calibration.json \
    ~/.cache/nexarch-mb-audit/work
```

Grading took 2m56s in total (about 58 s per file). The T80 sample is analysed by the same code as a
reference row; its stored calibration file is only compared with the builder's output (method check), never
applied to the master-binpacks files.

## Results: existing label vs SF19 (10,000 positions per file)

Scores are centipawns from the side to move. "Mate" rows use SF19's ±30000 mate score.

| metric | wrongIsRight | data_pv-2 | nodes5000 | T80 reference (30,000) |
|---|---:|---:|---:|---:|
| Pearson | 0.956 | 0.942 | 0.942 | 0.847 |
| Spearman | 0.928 | 0.970 | 0.970 | 0.946 |
| MAE (cp) | 45.3 | 114.2 | 60.7 | 668.5 |
| median \|difference\| (cp) | 20 | 38 | 34 | 15 |
| mean signed difference (SF19 − label) | +6.2 | +8.1 | +6.9 | −19.7 |
| OLS slope (SF19 on label, \|label\| ≤ 2000) | 0.88 | 0.65 | 0.88 | 0.48 |
| sign agreement, both \|·\| ≥ 30 | 99.61% | 99.64% | 99.33% | 99.88% |
| sign agreement, both \|·\| ≥ 100 | 100% | 99.96% | 99.98% | 100% |
| \|difference\| > 100 cp | 12.2% | 25.8% | 16.5% | 13.3% |
| \|difference\| > 300 cp | 1.28% | 9.92% | 1.73% | 8.69% |
| \|difference\| > 600 cp | 0.32% | 4.02% | 0.43% | 7.41% |
| label \|·\| ≤ 50 but SF19 ≥ 300 | 0.08% | 0.09% | 0.06% | 0.00% |
| label \|·\| ≥ 300 but SF19 ≤ 50 | 0.03% | 0.04% | 0.00% | 0.02% |
| SF19 mate positions | 2 | 32 | 9 | 1,201 |
| of those: label sign agrees | 100% | 100% | 100% | 100% |
| of those: \|label\| ≥ 1000 | 100% | 93.8% | 77.8% | 100% |
| of those: \|label\| ≤ 50 | 0% | 0% | 0% | 0% |

**By game phase (raw MAE, cp):**

| pieces | wrongIsRight | data_pv-2 | nodes5000 | T80 ref |
|---|---:|---:|---:|---:|
| 30–32 | 34.2 | 36.7 | 55.1 | 15.6 |
| 26–29 | 36.6 | 42.7 | 53.9 | 84.7 |
| 20–25 | 44.2 | 48.2 | 55.6 | 226.6 |
| 13–19 | 42.8 | 65.1 | 55.4 | 473.3 |
| 7–12 | 47.3 | 155.9 | 62.8 | 1,080.9 |
| 2–6 | 46.0 | 234.4 | 76.7 | 2,907.1 |

`data_pv-2` is the outlier: its labels diverge from SF19 most in the endgame, which is the phase the pilot is
meant to improve. `wrongIsRight` is uniform across phases; `nodes5000` is slightly worse in the endgame.

**By label range (mean signed difference, SF19 − label, cp):**

| label range | wrongIsRight | data_pv-2 | nodes5000 |
|---|---:|---:|---:|
| < −600 | +137.0 | +406.6 | +142.2 |
| −600…−300 | +5.5 | +73.4 | +16.9 |
| −300…−100 | +21.7 | +46.9 | +32.4 |
| −100…−30 | +23.0 | +21.2 | +24.3 |
| −30…30 | +2.6 | +4.2 | +3.6 |
| 30…100 | −10.9 | −5.6 | −3.8 |
| 100…300 | −0.8 | −19.4 | −15.6 |
| 300…600 | +9.6 | −56.4 | +3.4 |
| > 600 | −129.4 | −405.4 | −127.2 |

The pattern is compression: the labels are more extreme than SF19 in both tails, most strongly for
`data_pv-2`. Sign agreement stays ~100% in the tails; the difference is magnitude, not direction.

## Results after a per-file calibration (5-fold cross-validation)

The calibration maps the file's own label to SF19's win probability (41 equal-width bins over the file's
label range, weighted isotonic/PAVA fit, logit-linear extrapolation beyond the sampled bins). The table is
the held-out-fold result, so it is the honest generalisation estimate.

| metric | wrongIsRight | data_pv-2 | nodes5000 | T80 ref |
|---|---:|---:|---:|---:|
| residual MAE (cp) | 39.0 | 50.2 | 50.0 | 34.3 |
| OLS slope after calibration | 1.02 | 1.02 | 1.03 | 0.91 |
| \|difference\| > 100 cp | 10.7% | 14.0% | 14.3% | 6.9% |
| \|difference\| > 300 cp | 0.54% | 1.14% | 0.67% | 1.93% |
| \|difference\| > 600 cp | 0.06% | 0.18% | 0.11% | 0.19% |

**CV residual MAE by piece count (cp):**

| pieces | wrongIsRight | data_pv-2 | nodes5000 |
|---|---:|---:|---:|
| 30–32 | 37.1 | 34.1 | 44.7 |
| 26–29 | 32.0 | 38.3 | 45.1 |
| 20–25 | 39.7 | 45.0 | 49.4 |
| 13–19 | 38.7 | 50.5 | 49.3 |
| 7–12 | 40.3 | 53.8 | 51.8 |
| 2–6 | 37.1 | 56.3 | 51.1 |

After calibration the three files are comparable: 39–50 cp residual, slopes ~1.0, and 0.5–1.1% of positions
still differing by more than 300 cp. `wrongIsRight` remains the best; `data_pv-2` remains the weakest in the
endgame (56 cp at 2–6 pieces).

**Mate handling.** SF19 finds mate in only 2/32/9 of the 10,000 positions. In every case the label's sign
agrees, 78–100% of them have |label| ≥ 1000, and none is near zero. Mate scores are therefore represented,
not lost. The reverse check (label ≥ 1000, SF19 not mate) is in `results.json`.

**Calibration files** (`calibration-<file>.json`, same `x_cp_stm`/`p_stm` keys as
`nets/t80-calibration.json`):

| file | points | x range | p at the ends |
|---|---:|---|---|
| wrongIsRight | 27 | −3419…4213 | 0.0025…0.967 |
| data_pv-2 | 32 | −4138…4718 | 0.0132…0.945 |
| nodes5000 | 30 | −4745…4768 | 0.0516…0.911 |

The point counts are below 41 because bins with no graded positions are not emitted; the ends are extended to
the file's full label range by logit-linear extrapolation. Nothing applies these files yet.

## What this means

- **The labels are directionally sound.** 99.3–99.6% sign agreement at |·| ≥ 30 cp and ~100% at ≥ 100 cp, in
  every phase, with mates preserved.
- **The raw magnitudes are compressed.** The labels are more extreme than SF19 (slopes 0.65–0.88), most
  strongly in `data_pv-2`'s endgames. A per-file calibration is therefore **mandatory**; the T80 calibration
  must not be reused.
- **After calibration the residual disagreement is 39–50 cp**, against 34 cp for T80's own labels on the same
  test. The SF labels are somewhat noisier than T80's, but in the same range.
- **`wrongIsRight` is the strongest candidate** (39 cp, 0.54% > 300 cp, uniform across phases).
  **`nodes5000` is next** (50 cp, 0.67% > 300 cp). **`data_pv-2` is the weakest** (50 cp overall but 56 cp in
  the endgame and 14% > 100 cp); if a pilot proceeds, it should either be dropped or explicitly checked in
  the endgame.

This is a label-quality result only. It says nothing about whether the positions improve playing strength;
that is the A/B question, and no A/B has been run.

## Caveats

- SF19 at 20k nodes is a **reference**, not ground truth. "Disagreement" means "differs from SF19", not
  "wrong".
- `tools/grade.py` reconstructs FENs from the packed record: castling rights are inferred from king/rook
  placement and en passant is omitted. This is the same limitation as the T80 calibration.
- The calibration is fitted on 10,000 positions per file; the 5-fold CV numbers above are the generalisation
  estimate. The curve covers the full label range by extrapolation beyond the sampled bins.
- The T80 builder check (same code on the T80 sample) gives a curve within 0.013 mean |Δp| of
  `nets/t80-calibration.json` (41 vs 105 points, PAVA smoothing). This validates the method; it is not used
  for the master-binpacks files.
- The Brier-vs-outcome numbers in `results.json` are secondary: the label comes from the engine that played
  the game, so it has an advantage over an independent engine's eval. They are recorded, not used to rank
  the files.
- Provenance of the files (which book, which net) comes from the upstream wiki and linrock's page, not from
  the files themselves.

## Files and hashes

`sha256sums.txt` lists every artifact in this directory plus the engine binary. `selection.json` records the
source sample, its hash, the selected indices and the output hash for each file. `grade-<file>.log` is the
grader's output.
