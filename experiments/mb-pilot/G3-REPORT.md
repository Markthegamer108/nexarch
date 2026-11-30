# G3 report: master-binpacks pilot calibration and SF19 spot check

Date: 2026-11-29. **G3 complete; stopped before G4 (mixture).** Scope:
- **Done:** the accepted per-file calibrations were applied without refitting, the distributions were checked,
  and a 1,000-position SF19 spot check was run. SF19 ran on the CPU only.
- **Not done:** no training, no GPU, no cleanup, nothing committed.
- **Untouched:** the corpus, weights, checkpoints, holdout sets, training configurations, h1024 and E2-TM.

## Result

| G3 criterion (plan §10) | result |
|---|---|
| per-file calibration applied | **PASS.** Both accepted files were applied unchanged with `tools/rescale_scores.py`. An independent re-implementation reproduces every one of the 100M calibrated labels exactly. |
| provenance complete | **PASS.** `g3/pilot-manifest.json` has the per-shard provenance listed in plan §5. Every recorded hash was re-verified. |
| post-rescale distribution sane | **PASS, with documented tail properties (§3).** No NaN, no clipping, monotone mapping. Extrapolated labels are 0.011% (wrongIsRight) and 0.001% (nodes5000). Decisive labels are capped by the tables' end plateaus. |
| 1,000-position SF19 spot check, residual MAE ≤ 60 cp | **PASS: 45.5 cp** population-weighted (95% CI 42.7–48.5). The unweighted stratified sample gives 54.4 cp (51.2–57.6). |

**One finding to review: nodes5000 is weaker than its calibration estimate.**
- Its population MAE is **57.3 cp (95% CI 51.5–63.0)**, against 50.0 cp in the calibration's 5-fold CV.
  The interval straddles 60.
- The gap is in the positions, not the mapping. Before calibration, the pilot's nodes5000 labels already
  differ from SF19 by 6.7 cp more than the calibration sample's did. The calibration's improvement is the
  same as in CV (−10.1 vs −10.7 cp).
- The excess is in endgames, where SF19 is more decisive than the calibrated labels (§5, §6).
- wrongIsRight matches its CV estimate: 37.7 cp vs 39.0.

Also done: the Lichess correction in both audit reports (§8).

## 1. Calibration applied

| | wrongIsRight | nodes5000 |
|---|---|---|
| calibration file | `experiments/mb-calibration/calibration-wrongIsRight_nodes5000pv2.json` | `experiments/mb-calibration/calibration-nodes5000pv2_UHO.json` |
| sha256 (equal to the accepted value in plan §5) | `b5b9ba040dfd9737b58a3eac5b6120055dcf45159de91ff4843bffb263bf4cbf` | `9b8707e7413be20a286a098496cc340f81ab4e8682518c7b95415691918e98af` |
| table | 27 points, label −3419…4213, p 0.0025…0.9673 | 30 points, label −4745…4768, p 0.0516…0.9108 |
| input (G2 output, verified, never modified) | `pilot-wrongIsRight-60M.bin` (`61defe72…`) | `pilot-nodes5000-40M.bin` (`198feea8…`) |
| rescale run | 60,000,000 positions in 17 s | 40,000,000 positions in 50 s |
| non-score bytes changed | 0 records | 0 records |
| independent re-implementation ≠ tool output | 0 records | 0 records |
| non-finite intermediates | 0 | 0 |
| p clipped at 0.001 / 0.999 | 0 / 0 | 0 / 0 |
| raw label beyond the table (end value held) | 223 below, 16 above | 124 below, 43 above |
| sign changes at \|raw\| ≥ 30 | 0 | 0 |
| mapping monotone non-decreasing | yes | yes |

How the calibration was applied:
- **Method.** Each G2 output was hash-checked, copied, and the copy hash-checked again. Then the unchanged
  pipeline tool ran on the copy: `tools/rescale_scores.py --calibration <file> <copy>`. Nothing was refit,
  and the T80 calibration was not used.
- **Independent check.** `g3_calibrate.py` recomputes every label with
  `p = clip(interp(raw_stm, x, p), 0.001, 0.999)`, `cal = round(400·ln(p/(1−p)))`. It agrees with the tool
  on all 100M records.
- **Raw and calibrated scores are kept together:**
  - `scores-<source>.npz` holds `raw_white` and `calibrated_white`, aligned record by record with the
    calibrated shard.
  - The raw-score G2 shards are unchanged.
  - Each calibrated shard has the tool's `.rescaled` marker, which names the calibration source.

## 2. Distributions (side-to-move view, all 100,000,000 labels)

| statistic | wrongIsRight raw | wrongIsRight calibrated | nodes5000 raw | nodes5000 calibrated | combined raw | combined calibrated |
|---|---:|---:|---:|---:|---:|---:|
| mean | +2.3 | +8.6 | +4.0 | +12.2 | +3.0 | +10.0 |
| std | 309.8 | 262.8 | 379.8 | 319.2 | 339.5 | 286.7 |
| min / max | −4806 / 4755 | −2396 / 1355 | −4802 / 4806 | −1165 / 929 | −4806 / 4806 | −2396 / 1355 |
| p0.1 / p1 / p5 | −1485 / −913 / −554 | −838 / −714 / −513 | −1621 / −1008 / −660 | −918 / −755 / −602 | −1531 / −957 / −604 | −857 / −735 / −547 |
| p25 / p50 / p75 | −49 / 0 / 53 | −37 / 3 / 53 | −143 / 0 / 154 | −116 / 6 / 142 | −81 / 0 / 89 | −63 / 3 / 86 |
| p95 / p99 / p99.9 | 563 / 922 / 1492 | 541 / 759 / 900 | 665 / 1015 / 1646 | 615 / 824 / 929 | 612 / 963 / 1546 | 573 / 785 / 929 |
| \|s\| p50 / p90 / p99 | 51 / 560 / 1069 | 45 / 525 / 790 | 149 / 663 / 1177 | 129 / 609 / 855 | 85 / 608 / 1119 | 75 / 561 / 814 |
| draw band \|s\| ≤ 20 | 37.68% | 39.57% | 20.87% | 22.05% | 30.96% | 32.56% |
| draw band \|s\| ≤ 50 | 49.96% | 51.89% | 30.30% | 32.32% | 42.10% | 44.06% |
| draw band \|s\| ≤ 100 | 60.72% | 62.68% | 41.34% | 44.33% | 52.97% | 55.34% |
| \|s\| ≥ 500 | 12.09% | 11.15% | 17.58% | 16.09% | 14.29% | 13.12% |
| \|s\| ≥ 1000 | 1.359% | 0.044% | 2.131% | 0.089% | 1.667% | 0.062% |
| \|s\| ≥ 2000 | 0.0484% | 0.0007% | 0.0866% | 0 | 0.0637% | 0.0004% |
| at the ±2763 rescale bound | 0 | 0 | 1 (a raw value, not a clip) | 0 | 1 | 0 |
| mate- or TB-encoded labels | 0 | 0 | 0 | 0 | 0 | 0 |
| exactly 0 | 20.3% | 0.51% | 10.2% | 0.30% | 16.3% | 0.43% |

Notes on the table:
- **No mate scores.** The converter turns a binpack mate or tablebase-win score into more than 15,000 cp.
  The largest raw |label| is 4,806 cp, so no mate-encoded labels are present.
- **The rescale bound** is ±2763: p is clipped at 0.001/0.999. The plan text says ±2760.
- **Game results** (draw share): wrongIsRight 61.0%, nodes5000 44.9%, combined 54.5%. The audit samples gave
  63.7% and 47.6%. Recorded only; the WDL setting is unchanged, as plan §6 says.

**By phase (calibrated labels):**

| phase (pieces) | wrongIsRight share | mean \|cal\| | \|cal\| ≤ 50 | \|cal\| ≥ 500 | nodes5000 share | mean \|cal\| | \|cal\| ≤ 50 | \|cal\| ≥ 500 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| middlegame (≥ 21) | 10.7% | 96.5 | 47.4% | 1.6% | 25.3% | 161.3 | 21.6% | 3.6% |
| late middlegame (11–20) | 43.1% | 149.7 | 45.7% | 8.6% | 40.7% | 228.0 | 28.3% | 16.3% |
| endgame (≤ 10) | 46.2% | 171.9 | 58.7% | 15.7% | 34.1% | 251.5 | 45.0% | 25.1% |

## 3. Calibration anomaly census (`g3/g3-anomalies.json`; nothing refit)

- **Clipping.** None. No record reaches the ±2763 p-clip bound (max |cal| 2396), and the int16 range is
  never approached.
- **NaN / inf.** None.
- **Extrapolation.**
  - Both tables were extended by one logit-linear point at each end, from the last graded bin centre to the
    file's audited label range.
  - wrongIsRight: 6,304 records (0.0105%) lie on these segments or beyond:
    - low end: raw −3419…−2400 → −2396…−1429, 4,619 records;
    - high end: raw 2846…4213 → 1116…1355, 1,446 records;
    - beyond the table, held at the end values: 239 records.
  - nodes5000: 401 records (0.0010%). Its extrapolated points equal its end plateaus, so nothing changes
    there.
- **End plateaus and saturation (PAVA pooling).**
  - nodes5000: every raw label ≥ +1371 maps to **+929** (99,291 records, 0.25%). Every raw label ≤ −2093 maps
    to **−1165** (13,587 records, 0.034%).
  - wrongIsRight has interior plateaus at:
    - −839 (raw −1766…−1489, 34,403 records);
    - +900 (raw 1328…1769, 81,113 records);
    - +946 (9,091 records);
    - +1116 (6,196 records).
- **Asymmetric ranges.**
  - wrongIsRight spans −2396…+1355. Its losing end reaches −2396 only through the extrapolated segment
    (4,842 records below raw −2400).
  - nodes5000 spans −1165…+929.
- **Decisive labels are less extreme than T80's.**
  - Only 0.044% and 0.089% of records are calibrated to |cal| ≥ 1000, against 1.36% and 2.13% before
    calibration.
  - For comparison only (not applied): the T80 table `nets/t80-calibration.json` ends at p 0.0052…0.9957,
    i.e. about ±2100 cp. Comparable decisive positions therefore get softer targets from the pilot than
    from the T80 part of the corpus.
  - This is what the accepted method produces: a mean SF19 win probability per label bin, so labels that
    SF19 sometimes disputes are pulled in.
- **Zero shift.**
  - Raw 0 maps to +3 (wrongIsRight) and +6 (nodes5000) for the side to move.
  - Sign changes occur only for raw −4…−1 (→ 0…+2) and −7…−1 (→ 0…+5): 1,197,046 and 828,690 records.
    None occurs at |raw| ≥ 8.
  - The mean label rises from +2.3 to +8.6 and from +4.0 to +12.2 cp. On the spot check, the calibrated
    labels show no bias against SF19 (−1.9 cp, CI −6.3…+2.5), while the raw labels' bias is +8.4 cp.

## 4. Spot-check design (fixed before grading; `g3_spot_select.py`)

- **Allocation.** 1,000 positions: 600 wrongIsRight + 400 nodes5000 (the pilot's split).
  - 9 strata per source: phase (≥ 21 / 11–20 / ≤ 10 pieces) × |calibrated label| (≤ 50 / 51–300 /
    > 300 cp).
  - Equal allocation (66–67 and 44–45 per stratum), uniform draws inside each stratum.
  - Seeds: 20261130 (wrongIsRight) and 20261131 (nodes5000).
  - Stratum population counts are recorded and give each position a population weight.
- **Independent of the 30,000-position calibration set:**
  1. **Ranges.**
     - The calibration positions came from the audit's eight 4 MiB ranges at (2k+1)/16 of each file.
     - The 16 G1 ranges per file sit at (2k+1)/32 and never overlap them. The closest gap is 212 MB
       (wrongIsRight) and 1.24 GB (nodes5000).
     - The two wrongIsRight top-up ranges start exactly at audit ranges r0 and r7 and contain them. All
       6,573,222 selected top-up records were therefore made ineligible (raw index ≥ 61,230,159).
     - The boundary was verified record by record: the converted top-up tail equals raw records
       61,230,159…68,850,858, with 0 mismatches.
  2. **Positions.** No spot position equals any of the 30,000 calibration positions, by canonical words,
     across all three calibrated files including data_pv-2. 0 candidates had to be rejected, and the final
     check found 0 overlaps.
- **Grading.**
  - Exactly the calibration's command: `tools/grade.py --config experiments/mb-calibration/referee-sf19.json
    --nodes 20000 --workers 6`.
  - Engine: Stockfish 19 (`engines/bin/stockfish`, sha256 `0f83d24c…`, equal to the calibration's), 1 thread,
    16 MB hash.
  - 1,000/1,000 positions graded, 0 missing.
  - **A second run was byte-identical** (same meta-file sha256), so all 1,000 SF19 scores are deterministic.
- **FENs.** Built by `tools/relabel_ensemble.to_fen`, the grader's own function, so they are exactly the
  strings SF19 received. Castling rights are inferred from king/rook placement and no en passant square is
  given, as in the calibration. python-chess accepts all 1,000 as valid.
- **Conventions.** As in `analyze_calibration.py`:
  - scores are from the side to move;
  - residual = SF19 − label;
  - SF19 mates are excluded from MAE, bias and correlation, and reported separately.
- **Two estimates.**
  - **Population:** weighted to the 100M positions; the gate uses this one.
  - **Sample:** equal-allocation, so decisive positions are over-represented.
  - 95% intervals: stratified bootstrap, 2,000 replicates.

## 5. Spot-check results (`g3/spot/g3-spot-check.json`)

**Overall (1,000 positions; 0 SF19 mates):**

| labels | estimate | MAE (95% CI) | median \|r\| | bias SF19 − label | Pearson | slope (SF19 on label) | \|r\| > 100 | \|r\| > 300 | sign agreement (both \|·\| ≥ 30) | mean \|Δp\| |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| calibrated | population | **45.5** (42.7–48.5) | 24 | −1.9 (−6.3…+2.5) | 0.972 | 1.036 | 12.3% | 0.58% | 99.8% | 0.023 |
| calibrated | sample | 54.4 (51.2–57.6) | 34 | −2.8 | 0.969 (Spearman 0.969) | 1.018 | 16.0% | 0.60% | 99.5% | 0.027 |
| raw (before calibration) | population | 53.7 | 27 | +8.4 | 0.958 | 0.886 | 14.9% | 1.21% | 99.8% | 0.025 |
| raw (before calibration) | sample | 62.4 | 40 | +8.0 | 0.960 | 0.889 | 17.9% | 1.20% | 99.6% | 0.029 |

On the same positions, the calibration removes the raw labels' +8 cp bias and their 0.89 slope (labels too
extreme). It lowers the MAE by 8 cp.

**By source:**

| source | estimate | MAE (95% CI) | median | bias (95% CI) | Pearson | slope | \|r\| > 100 | \|r\| > 300 | raw-label MAE | calibration CV MAE (raw) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| wrongIsRight (600) | population | **37.7** (34.7–40.7) | 18 | −2.1 (−6.9…+2.7) | 0.973 | 1.021 | 9.2% | 0.13% | 44.5 | 39.0 (45.3) |
| wrongIsRight (600) | sample | 51.5 (47.7–55.7) | 31 | −1.8 | 0.968 | 1.000 | 14.7% | 0.33% | 58.9 | |
| nodes5000 (400) | population | **57.3** (51.5–63.0) | 36 | −1.6 (−10.5…+7.2) | 0.971 | 1.049 | 16.8% | 1.25% | 67.4 | 50.0 (60.7) |
| nodes5000 (400) | sample | 58.7 (53.4–63.9) | 39 | −4.2 | 0.971 | 1.041 | 18.0% | 1.00% | 67.6 | |

**By phase (MAE, cp; population estimate, sample estimate in brackets):**

| phase | n | pooled | wrongIsRight | nodes5000 |
|---|---:|---:|---:|---:|
| middlegame (≥ 21 pieces) | 336 | 48.2 (54.7) | 43.2 (55.5) | 51.3 (53.6) |
| late middlegame (11–20) | 334 | 44.7 (49.7) | 38.4 (47.4) | 54.9 (53.2) |
| endgame (≤ 10) | 330 | 45.2 (58.8) | 35.7 (51.7) | **64.5** (69.4) |

Signed bias by phase (population; SF19 − label):
- wrongIsRight: −3.5 / +2.1 / −5.8 cp.
- nodes5000: +4.3 / +3.9 / −12.7 cp. Its endgame slope is 1.08.

**By score band (MAE, population):**

| band | pooled | wrongIsRight | nodes5000 |
|---|---:|---:|---:|
| \|label\| ≤ 50 | 14.3 | 13.0 | 17.4 |
| 51–300 | 56.8 | 55.0 | 58.8 |
| > 300 | 87.9 | 76.6 | 100.2 |

- The worst cell is **nodes5000 endgame, > 300 cp**: MAE 122.8, median 100, bias −16.4, slope 1.07, n = 44.
  Half its positions differ by more than 100 cp. An example is raw +1537 → +929 (the plateau) against SF19
  +1212.
- The corresponding wrongIsRight cell has MAE 73.4.
- In the near-level band Pearson is only ~0.5. That band's label range is just ±50 cp, which limits
  correlation; its MAE is 14 cp.

**By piece count (population MAE, spot n in brackets) against the calibration's CV:**

| pieces | wrongIsRight spot | wrongIsRight CV | nodes5000 spot | nodes5000 CV |
|---|---:|---:|---:|---:|
| 30–32 | 30.1 (3) | 37.1 | — (< 3) | 44.7 |
| 26–29 | 38.8 (59) | 32.0 | 44.2 (50) | 45.1 |
| 20–25 | 41.1 (156) | 39.7 | 53.0 (91) | 49.4 |
| 13–19 | 39.3 (123) | 38.7 | 61.8 (86) | 49.3 |
| 7–12 | 35.1 (209) | 40.3 | 57.9 (132) | 51.8 |
| 2–6 | 39.8 (50) | 37.1 | 64.7 (39) | 51.1 |

**Mates and outliers:**
- **Mates.** SF19 reported no mate among the 1,000 positions. The calibration samples had 2 and 9 per
  10,000, so 0–1 was expected.
- **Outliers.**
  - 6 positions (0.6%) have |r| > 300, and 1 has |r| > 500.
  - That one is spot 487 (wrongIsRight middlegame): calibrated −442 (raw −468), but SF19 gives +87.
  - The 15 largest residuals are listed with FENs in `g3-spot-check.json`.

**Paired data for every position:** `g3/spot/spot-check.csv` (1,000 rows; the same columns are in
`spot-check.npz`). Columns:
- source, phase, band;
- pieces, side to move, fullmove, halfmove, game result;
- shard file, shard index and raw-file index;
- the exact FEN and its python-chess validity;
- the raw label (White and side-to-move view);
- the calibrated label (both views);
- the SF19 score from the side to move, a mate flag, and the SF19 score from White's view;
- the label in the grader's output record;
- both residuals and the population weight.

## 6. Interpretation and options

- **The gate passes** on the pre-registered criterion, under both estimates.
- **wrongIsRight transfers cleanly.** Its spot results match the calibration's own figures: 37.7 vs 39.0 cp
  calibrated, 44.5 vs 45.3 raw.
- **nodes5000: the positions are harder, not the mapping worse.**
  - The pilot's nodes5000 positions disagree with SF19 more than the audit sample did, by the same ~7 cp
    both before calibration (67.4 vs 60.7) and after (57.3 vs 50.0).
  - The calibration's improvement is unchanged (−10.1 vs −10.7 cp), so the mapping transfers.
  - Plausible causes, not tested:
    - G2 assigned the 1.22M positions shared with wrongIsRight to wrongIsRight;
    - G2 removed corpus overlaps;
    - the G1 ranges sample different parts of the 40 GB file than the audit ranges did.
  - The excess sits in endgames. There SF19 is more decisive than the calibrated label (slope 1.08); the
    +929 / −1165 plateaus explain part of it.
- **Options; none has been done:**
  - **a. Accept G3 and watch it in G5 (recommended).** Accept G3 as passed. Carry the nodes5000 endgame
    finding into G5's frozen phase-stratified validation, so an endgame regression would be visible.
  - **b. Grade more nodes5000 positions first.** Before G4, run a supplementary nodes5000-only SF19 check:
    e.g. 3,000 more positions, about 25 s of CPU. That would narrow the 51.5–63.0 interval.
  - **c. Change the calibration.** A phase-aware or refitted nodes5000 calibration would change the accepted
    methodology. It would need your explicit approval and a new spot check.

## 7. Provenance manifest (`g3/pilot-manifest.json`, `g3_manifest.py`)

The manifest covers each shard:
- dataset, revision `1e095a75…` and file;
- whole-file sha256: the HF LFS oid, which every range response's `x-linked-etag` equalled;
- all 16 + 2 or 16 byte ranges, with offset, content-range, chunk count, part sha256, positions read and
  positions kept;
- the combined range file and its sha256;
- the converter: `tools/binpack/binpack2nexarch.cpp` at `e668d44`, binary sha256 `e429f81b…` (built 1.8 s
  after the source's last edit; usage and summary strings match), nnue-pytorch headers `aa7f4818`, default
  `filter=1`;
- the conversion output with its sha256;
- the dedup method and index hashes;
- the counts before and after each step:
  - wrongIsRight: 90,958,977 read → 68,850,859 kept → 64,119,408 distinct → 62,160,697 unique new →
    60,000,000 selected;
  - nodes5000: 87,177,528 → 64,208,208 → 61,062,939 → 60,341,369 → 40,000,000;
- the hash-priority selection rule (no random seed), with the selected-index sha256;
- the calibration file, sha256, command and marker;
- the sampling seeds;
- the final sha256;
- the ODbL-1.0 licence note (plan §9).

Also recorded:
- **Tool hashes:** `tools/rescale_scores.py`, `grade.py` and `relabel_ensemble.py` are recorded with their
  git blobs; none differs from HEAD.
- **Script hashes:** every pilot script.
- **Re-verification:** all 8 large artifacts were re-hashed at manifest time and equal the recorded values.
  These are the raw conversions, G2 outputs, calibrated shards and paired scores.
- **Top-up evidence:** `experiments/mb-pilot/topup-manifest.json` is a copy of the G1 top-up manifest the
  shard entry draws on.

## 8. Lichess correction in the audit reports

Both reports keep their original text and conclusions; each now has an explicit, dated correction note.
- `experiments/GEN5-T91-PREACQUISITION-AUDIT.md`: a note in §4, plus inline markers at the two "0.73B not
  local" statements.
- `experiments/GEN5-MB-PREACQUISITION-AUDIT.md`: a note in §4 with the exact G2 comparison, inline markers at
  two statements, and an entry under "Method notes and corrections".

What the notes say:
- **What was local.** All 20 Lichess-evals shards (289,759,105 records, dated 2026-11-22) were already local
  when the audits ran.
- **Verification.** During G2 they were verified byte-for-byte against the members of the Kaggle archive,
  whose MD5 equals the server ETag.
- **What was not local.** Only fishnet 2025-01 was not local.
- **The proxy's size.** The three-shard proxy found about a third of the Lichess overlap. For the two pilot
  files it found 0.91% / 0.34% of records, against 2.79% / 1.49% with all 20 shards.
- **Why the conclusions stand.** More shards can only add overlap. T91's overlap gate already fails on the
  exact part alone, and the two selected master-binpacks files were measured exactly in G2.

`G2-REPORT.md` §9 says the reports had not been edited, which was true when it was written. G2 is closed, so
that report is left unchanged.

## 9. Resources (measured)

| step | wall time | notes |
|---|---:|---|
| apply both calibrations and check all 100M records | 2 min 5 s | tool time 17 s + 50 s; peak private memory 3,365 MiB, peak RSS 5,888 MiB |
| top-up boundary check | seconds | streaming conversion of the 31.5 MB tail; no output file written |
| spot-check selection | 4.0 s | |
| SF19 grading, twice | 8.0 s + 8.1 s | 6 single-thread SF19 processes, CPU only |
| anomaly census | 8.7 s | |
| provenance manifest with re-hashing (~11 GB) | 11.7 s | |

- **Disk.** G3 added 3.4 GB under `~/.cache/nexarch-mb-pilot/g3/`: two calibrated shards (3.2 GB) and the
  paired scores (0.4 GB). 15 GB is free now.
- **GPU.** None used.

## 10. Artifacts

Large artifacts, kept in `~/.cache/nexarch-mb-pilot/g3/`:

| file | records | sha256 |
|---|---:|---|
| `pilot-wrongIsRight-60M.calibrated.bin` | 60,000,000 | `6533e38d5b32146369fa6bacecd12751b3381851512add3dab4ec6621bf69481` |
| `pilot-nodes5000-40M.calibrated.bin` | 40,000,000 | `ff657cd54678c1c55558562d702bdcbbfc5324ab75d7a11f2aa180193e1d030a` |
| `scores-wrongIsRight_nodes5000pv2.npz` (raw + calibrated) | 60,000,000 | `776b86aef37c8f42359d4f65a93aa19e87da91c0b9a1a12fb2953f916c463996` |
| `scores-nodes5000pv2_UHO.npz` (raw + calibrated) | 40,000,000 | `5c46cc78e2dbd7ea09c846e70a6a5a062b9aaada14f6d0e0ab46cb4daabbb48e` |

The G2 raw-score shards are unchanged: `~/.cache/nexarch-mb-pilot/g2/final/pilot-wrongIsRight-60M.bin`
(`61defe72…`) and `pilot-nodes5000-40M.bin` (`198feea8…`).

Evidence in the repository, `experiments/mb-pilot/g3/` (identical copies are also in the cache directory):

| file | sha256 |
|---|---|
| `spot/spot-check.csv` (paired FEN / labels / SF19, 1,000 rows) | `ea71246480a6c4e355eb5e1a4995db988ab20737921b61512d30c5053c3b86d8` |
| `spot/spot-check.npz` | `49f715be62c8c19d2931e590eddd432360899c8ee3d7fd93c310087c1c4eb5b8` |
| `spot/g3-spot-check.json` (all spot metrics) | `31522e3696bd3fe3174a1291f195990c95db637b7eb4d73a73ae02e2a441a8ff` |
| `spot/spot.bin` (graded input, calibrated records) | `ea940ae314a52ae09bef7963cc08d85f7a1378a808aa6c2d9a637a4c5e55ff44` |
| `spot/spot-index.npz` (selection, raw + calibrated records) | `2a99ed26c40f9f7dffd16790eec5ee34fcf2db0fb9d5ee3334201227d4f9dff6` |
| `spot/spot-selection.json` (design, strata, independence evidence) | `74e3d3140cb75c96ff134558da28cb5536604c19e12e34a94851dccc4e316b35` |
| `spot/spot.sf19` (grader output) | `9b68ab4d920e55751af2cf6edc9cfdf8904a3f95797b26fc691f219659136a50` |
| `spot/spot.sf19.meta.npz` and `spot/spot-rerun.sf19.meta.npz` (identical) | `b536f8a2e4e1f834bb7a50f4d8de17e8a4888be92f37b92485ffbd7f6540b5aa` |
| `g3-calibration.json` (application checks and distributions) | `1607094c094b65cfec653e3a004807fb7f69302158d0834acea10cab48e28650` |
| `g3-anomalies.json` | `8d6cd9d2c516cc5d83bac7030f6c47970c67d79bb21a5d6bbf8b5da1ba99a087` |
| `pilot-manifest.json` | `c285e412b2226b3c36065c9e659cc0607192e4ec1f91716fcc78d3d6e793562b` |

Other files:
- **Logs:** `calibrate.out`, `spot-select.out`, `anomalies.out`, `spot/analyze.out`, the grader logs and the
  two `.rescaled` markers.
- **Scripts:** `g3_calibrate.py`, `g3_spot_select.py`, `g3_spot_analyze.py`, `g3_anomalies.py` and
  `g3_manifest.py`. Their hashes are in `sha256sums.txt` and `pilot-manifest.json`.

## 11. Caveats

- **SF19 is a reference, not ground truth.** SF19 at 20k nodes is the same reference the calibration used.
- **Grader behaviour.** The grader does not clear the hash between positions. This is identical to the
  calibration and deterministic for a given input, as the rerun shows.
- **FENs.** Castling rights are inferred and en passant is omitted, as in the calibration.
- **Weights and intervals.** Population weights come from the 100M stratum counts; the intervals are
  bootstrap percentile intervals.
- **Housekeeping.**
  - I removed `experiments/mb-pilot/__pycache__`, which running the scripts had regenerated, as in G2.
  - The 31.5 MB top-up tail used for the boundary check is in the session scratchpad
    (`/tmp/claude-1000/-home-mark-Documents-Default-Project/c5986883-8d09-441e-991e-ca3921286c82/scratchpad/topup-tail.binpack`).
  - Nothing else was deleted, and no cleanup was done.

## 12. Next

**G4 (fixed mixture manifest) is waiting for your review and approval.** No training approval is implied. The
nodes5000 decision in §6 is yours.
