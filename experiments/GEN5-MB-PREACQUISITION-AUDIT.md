# Gen 5 — Stockfish master-binpacks: pre-acquisition audit

Date: 2026-11-29. Dataset: [`official-stockfish/master-binpacks`](https://huggingface.co/datasets/official-stockfish/master-binpacks)
at revision `1e095a758c630bc58d0b6dac4da44fcd38ac89c2` (last modified 2026-04-12).

**Read-only audit.** No ingestion, no training, no GPU, no SF19 runs, no configuration changes, nothing
committed. Every one of the 13 files was sampled at eight evenly spaced 4 MiB byte ranges (104 ranges,
416 MiB downloaded in total). The ranges were cut to complete binpack chunks and every position in them was
counted; the analysis samples are every 20th–28th position, giving 261k–315k positions per file. Nothing was
converted in full. Scripts, logs and all numbers are in `experiments/mb-audit/` (`results.json`,
`containment.json`).

This audit follows the T91 method and standards (`experiments/GEN5-T91-PREACQUISITION-AUDIT.md`). T91 stays
NO-GO; nothing here reopens it.

## Verdict: GO for a small, narrowly scoped pilot — Stockfish-generated files only

**Pilot:** `wrongIsRight_nodes5000pv2` + `data_pv-2_diff-100_nodes-5000`, plus a small
`nodes5000pv2_UHO` slice; ≈ 1.2B positions (~38 GB `.bin`); gated on an SF19 label check and judged by a
fixed-step A/B. Do **not** ingest the full 287 GB.

**Why GO.** The Stockfish-generated files are the only category here that is both new and different:

* **New.** 2.2–5.2% of their records already occur anywhere in the exact Gen 5 corpus (T80 + self-play +
  graded g3, measured against regenerated corpus streams). That is 4–10× less overlap than T91 (20.5%) or the
  Lc0-derived files here (17–22%).
* **Different.** They are late-game heavy: 47–49% of positions have ≤ 12 pieces (62.5% for
  `wrongIsRight`), against 31% in T80. Stage 1 found 11 of 15 residual 1M-node failures were endgames, so
  this is the measured weakness.* **Informative labels.** Only 4.7–7.3% of near-level positions (|s| ≤ 50) are drawn in the SF files,
  against 73.5% in T80. Large evals agree with the result 95.9–98.6% of the time. Their labels are not just
  another copy of T80's.
* **Cheap to test.** 13.1 GB of source for the two main files; no relabelling required for the pilot.

**Why not the rest.**

| Category | Files | Decision | Reason |
|---|---|---|---|
| Lc0-derived | `T60T70wIsRightFarseer`, `farseerT74/75/76`, `training_data_pylon` | **No** | 17–22% corpus overlap, i.e. substantially T80's own data from older runs; label distribution already matches T80 after calibration; T91 showed newer Lc0 data is not automatically better, so older Lc0 data is weaker prior evidence |
| Lc0-derived, anomalous | `test80-2022-08` | **No** | only 3.80B positions, 11.15% marked; otherwise duplicates the T80 family |
| Label-degenerate | `fishpack32` | **No** | 60.7% draws but only 0.38% Black wins, max |s| 15,379, and 0.8% of positions above 500; its result field is not a usable game outcome. Stockfish itself uses it only for `ls-remap` and cross-checks, never as a training binpack |
| Uncertain result field | `wrongNNUE_02_d9` | **No for now** | 9.8% draws among |s| > 300 positions and a 15,383 cap; the result field does not look like a game outcome. Its positions are interesting (depth-9 hard positions) but cannot be used with a WDL target until the field is understood |
| Variant | `dfrc_n5000` | **No** | DFRC (Fischer-random) start positions, consistent with the earlier exclusion |

**The honest caveat.** Stockfish's own current recipe (`vondele/nettest/threats.yaml`) trains on these same
positions but **relabels them with an Lc0 BT4 net**; the original 5000-node labels are not what Stockfish
uses today. That may be pipeline unification rather than a verdict on the labels, but it means the labels
are the weakest part of the case, not the positions. The pilot therefore starts with an SF19 label check.

The prior on a large gain is modest. This project's own h1024 analysis found the last 1.5B positions were
worth ~+21 Elo per node (not significant), and the Stockfish wiki treats Stockfish-generated data as
from-scratch/stage-1 material with Lc0 data for retraining. The case for the pilot is the *composition*
change (endgames, decisive positions, no opening), not volume.

## 1. Upstream verification

| Item | Result |
|---|---|
| Repository / revision | `official-stockfish/master-binpacks` @ `1e095a758c630bc58d0b6dac4da44fcd38ac89c2`; created 2025-05-11, last modified 2026-04-12 |
| Licence tag | `odbl`; card is only front matter plus one sentence ("A stockfish binpack collection used for Neural Network training for nnue-pytorch") |
| Files | 13 binpacks, **287,102,341,739 bytes** (287.1 GB) — this is the sum of the current files. The HF API's `usedStorage` of 372.78 GB includes repository history (an uploaded-then-deleted t91 file) |
| Checksums | each file has an LFS sha256 (recorded in `results.json`); no MD5SUMS file |
| Chunk format | all 13 start `BINP` with ~1 MiB chunks (1,048,581–1,048,851 bytes) |
| History | `Disservin` uploaded `test80-2022-08` and the README (2025-05); `vondele` added the older Stockfish/Lc0 sets (2025-06); an April 2026 t91 upload was deleted |
| Provenance | card names the source projects only. The nnue-pytorch wiki and `robotmoon.com/nnue-training-data` document what each file is and which Stockfish nets used them (§2) |

**One correction to earlier repo notes.** `DATA.md` records "~4B" usable positions. The whole collection is
far larger: **≈ 108.8B positions** (estimate from bytes per position), ≈ 81.6B after our filter. `DATA.md`
should eventually be corrected; it is not changed here.

## 2. What is in each file

Confirmed from the wiki and linrock's training-data page:
- `nodes5000pv2_UHO`, `data_pv-2_diff-100_nodes-5000`, `multinet_pv-2_diff-100_nodes-5000` and
  `dfrc_n5000` are **Stockfish self-play** data.
  - `nodes5000pv2_UHO` uses the UHO book and fixed 5000 nodes with `random_multi_pv 4` and
    `random_multi_pv_diff 100`; the wiki calls it "the best playing nets for the UHO books and at least on
    par with the depth 9 dataset for others".
  - `data_pv-2_diff-100_nodes-5000` and `multinet_pv-2_diff-100_nodes-5000` carry the same fixed-node,
    PV-2, diff-100 recipe in their names; their opening book is not documented.
  - `dfrc_n5000` uses the DFRC book.
- `wrongIsRight_nodes5000pv2` and `wrongNNUE_02_d9` appear to be **hard-position subsets** (the name
  indicates positions where the then-current net was wrong). The wiki does not describe them; a forum post
  names `wrongIsRight_nodes5000pv2` as Stockfish data. Their exact selection rule is **not documented**.
- `T60T70wIsRightFarseer` is a **mix**: Lc0 T60/T70 data, Stockfish self-play from openings it usually gets
  wrong, and converted Lc0 Farseer data. The wiki: "currently one of the best datasets available."
- `farseerT74/75/76`, `training_data_pylon` and `test80-2022-08-aug-16tb7p.v6-dd.min` are **Lc0-derived**
  binpacks (T74–T76 and T80 Aug 2022 runs, converted to binpack). `training_data_pylon` is the first good
  Lc0-derived dataset according to the wiki; the "pylon" name is not documented.
- `fishpack32` is used by Stockfish only for `ls-remap-data` and cross-checks, not as a training binpack.

Measured composition (samples; full tables in `results.json`):

| file | bytes | est. positions | marked | in check | capture | keep (our filter) | fullmove median | pieces mean | ≤ 12 pieces | W/D/B |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| T60T70wIsRightFarseer | 32.98 GB | 13.68B | 0 | 6.9% | 16.3% | 76.7% | 29 | 18.5 | 33.3% | 27.5/47.8/24.7 |
| data_pv-2_diff-100_nodes-5000 | 31.58 GB | 10.31B | 0 | 9.7% | 16.1% | 74.2% | 39 | 14.4 | 47.0% | 41.3/47.0/11.7 |
| dfrc_n5000 | 37.48 GB | 12.46B | 0 | 9.5% | 17.6% | 72.9% | 41 | 15.5 | 44.7% | 32.0/43.8/24.2 |
| farseerT74 | 20.14 GB | 8.72B | 0 | 6.4% | 17.0% | 76.6% | 30 | 19.2 | 30.2% | 33.4/38.1/28.5 |
| farseerT75 | 46.98 GB | 20.53B | 0 | 6.5% | 17.0% | 76.5% | 30 | 19.2 | 30.3% | 32.3/41.2/26.4 |
| farseerT76 | 6.14 GB | 2.67B | 0 | 6.6% | 17.2% | 76.2% | 29 | 19.3 | 29.7% | 32.6/41.1/26.3 |
| fishpack32 | 5.58 GB | 2.56B | 0 | 7.7% | 15.9% | 76.4% | 32 | 18.0 | 30.2% | 38.9/60.7/0.4 |
| multinet_pv-2_diff-100_nodes-5000 | 27.64 GB | 9.44B | 0 | 9.6% | 16.2% | 74.2% | 39 | 14.1 | 48.7% | 41.1/47.0/11.9 |
| nodes5000pv2_UHO | 40.29 GB | 13.80B | 0 | 9.3% | 17.1% | 73.7% | 37 | 14.5 | 47.1% | 40.9/47.6/11.5 |
| test80-2022-08 | 10.81 GB | 3.80B | 11.15% | 7.4% | 16.3% | 65.1% | 39 | 15.7 | 37.7% | 26.7/51.2/22.2 |
| training_data_pylon | 14.37 GB | 6.36B | 0 | 6.0% | 17.1% | 76.9% | 28 | 19.9 | 27.0% | 29.8/43.8/26.4 |
| wrongIsRight_nodes5000pv2 | 7.32 GB | 2.36B | 0 | 11.2% | 13.1% | 75.7% | 33 | 11.8 | 62.5% | 18.5/63.7/17.8 |
| wrongNNUE_02_d9 | 5.78 GB | 2.14B | 0 | 10.5% | 14.2% | 75.3% | 34 | 10.4 | 69.3% | 27.6/45.7/26.8 |

W/D/B is White's view (the converter stores the result from White's perspective; verified in §3).

**Two composition findings that matter:**

1. **The Stockfish-generated files contain no opening positions.** Their minimum fullmove is 9; they have
   0% of positions at fullmove 1–5 and 3.5–4.5% at 6–10. The Lc0-derived files do have openings (7.8–11.4%
   at fullmove 1–5). So the SF files add late-middlegame/endgame material, not opening coverage.
2. **They are endgame-heavy.** `wrongIsRight` is 62.5% ≤ 12 pieces (42.6% at 7–12, 19.8% at 2–6) and
   `wrongNNUE_02_d9` 69.3%. T80 is 31% ≤ 12 pieces. This is the endgame weakness from Stage 1, from a new
   source.

## 3. Label semantics and score distribution

**Lc0-derived files.** These carry Lc0 Q values through the same converter scaling as T80:
- raw std 2,653–3,740, with 2–3% at the ±12,800 cap;
- on positions shared with the T80 corpus (6–8% of each sample, all openings) Pearson 0.966–0.984 and
  median |Δ| 5–11 cp;
- run through the T80 calibration they land at std 348–437 (T80 419–424) and |s| > 500 7–10% (T80 9.8–9.9%).

They are statistically the same kind of label as T80, from older runs.

**Stockfish-generated files.** These are Stockfish evaluations, and their scale differs from T80's:
- raw std 299–560, max |s| 4,213–4,798 (no ±12,800 cap);
- the logistic expected-score scale is k ≈ 120–160 cp, close to T80's 134, so within their own distribution
  the labels behave like centipawns;
- large evals agree with the result 95.9–98.6% of the time (fishpack32 99.6%, wrongNNUE_02_d9 90.1%).

**Calibration is the open risk.** The T80 calibration was fitted on Lc0 Q values, not Stockfish evaluations.
Applying it to SF files gives std 77–210, which is clearly too compressed (T80 419–424). There are only
18–77 shared positions per SF self-play file, so the scale cannot be checked against T80. **Do not reuse
`nets/t80-calibration.json` for these files.** The pilot's first step is an SF19 calibration, as for T91:
5,000 positions per file graded at 20k nodes (≈ 1 min per file at the measured 99 positions/s on 6 workers).

**Result field.** The converter stores the result from White's view. This was checked rather than assumed:
with the raw byte, the result agrees with the sign of the score for 98–99% of |s| > 300 positions in every
source. A side-to-move-relative reading would drop that to ~49%.

`fishpack32`'s result field is not a usable game outcome (0.38% Black wins, 60.7% draws, 0.8% above
|s| 500), and `wrongNNUE_02_d9`'s is doubtful (9.8% draws among |s| > 300 positions, vs 1.3–4.0%
elsewhere). Both are excluded from the pilot.

## 4. Overlap with the corpus

**Method.**
- The key is the one from `tools/audit_holdout.py`: piece placement + side to move.
- The exact corpus is T80 Jan/Feb/Mar 2024, regenerated with the same converter and `every` as
  `kaggle/prepare-t80.sh`, and it matched the logged corpus counts exactly (236,453,680 / 425,309,969 /
  538,931,679 records).
- Self-play (83,101,759) and graded g3 (33,516,621) were added from the local files.
- Proxies were used for the non-local fishnet/Lichess corpus parts: fishnet 2024-07 (342.5M) and the first
  three Lichess shards (34.6M of 289.8M).
- Each file's sample is every 20th–28th position across eight chunks spread through the file.

> **Correction (2026-11-29, made after this audit).** The Lichess part of the corpus was not non-local, as
> stated above.
> - **What was local.** All 20 Lichess-evals corpus shards were already on disk when this audit ran:
>   `data/lichess/lichess-data_0000.bin` … `lichess-data_0019.bin`, 289,759,105 records, dated 2026-11-22.
>   Only fishnet 2025-01 (435,613,130 records) was not local.
> - **Verification.** During G2 of the pilot, all 20 shards were verified byte-for-byte against Kaggle. Each
>   local shard's SHA-256 equals that of the matching member of the `nexarch-lichess-evals` dataset archive,
>   and the archive's MD5 equals the server ETag `45ce94763b2329e70e62bfb08aa86c37`
>   (`experiments/mb-pilot/g2/verify.json`).
> - **What stays unchanged.** The table below was computed exactly as described, with three shards as the
>   Lichess proxy, and is left as it is.
> - **Exact measurement since.** For the two files selected for the pilot, G2 measured overlap against the
>   complete corpus: all 20 Lichess shards plus the actual fishnet 2025-01 file
>   (`experiments/mb-pilot/G2-REPORT.md`, §5). The samples differ (audit ranges vs pilot ranges), so the
>   columns are close but not identical comparisons.
>
>   | share of records | wrongIsRight | nodes5000 |
>   |---|---:|---:|
>   | Lichess, three-shard proxy (this audit) | 0.91% | 0.34% |
>   | Lichess, all 20 shards (G2) | 2.79% | 1.49% |
>   | whole corpus incl. proxies (this audit) | 5.2% | 2.4% |
>   | whole corpus, exact (G2) | 5.88% | 3.08% |
>
>   The proxy found about a third of the Lichess overlap. The Lichess part of the "+ proxies" column below is
>   therefore probably an underestimate for the other files too. The fishnet proxy (a different month) was
>   close for these two files: 1.25% / 0.46% vs 1.34% / 0.63% exact.
> - **Effect on the conclusions: none.** The original conclusions stand.
>   - Correcting the Lichess part can only raise overlap, so it cannot reverse any exclusion.
>   - The two selected files have now been measured exactly, and both remain low-overlap.

| file | any T80 | self-play | graded g3 | **exact corpus** | + proxies |
|---|---:|---:|---:|---:|---:|
| T60T70wIsRightFarseer | 15.0% | 0.91% | 0.53% | **17.2%** | 17.8% |
| data_pv-2_diff-100_nodes-5000 | 1.6% | 0.54% | 0.25% | **2.6%** | 2.8% |
| dfrc_n5000 | 1.39% | 0.55% | 0.28% | **2.3%** | 2.4% |
| farseerT74 | 18.2% | 1.10% | 0.63% | **20.4%** | 21.3% |
| farseerT75 | 19.0% | 1.08% | 0.61% | **21.3%** | 22.0% |
| farseerT76 | 19.0% | 1.00% | 0.56% | **21.2%** | 22.3% |
| fishpack32 | 1.5% | 0.61% | 0.38% | **2.3%** | 3.0% |
| multinet_pv-2_diff-100_nodes-5000 | 1.9% | 0.69% | 0.34% | **3.0%** | 3.3% |
| nodes5000pv2_UHO | 1.01% | 0.72% | 0.38% | **2.2%** | 2.4% |
| test80-2022-08 | 1.14% | 0.06% | 0.03% | **1.7%** | 1.8% |
| training_data_pylon | 17.8% | 0.78% | 0.47% | **20.0%** | 20.6% |
| wrongIsRight_nodes5000pv2 | 2.44% | 1.67% | 0.85% | **4.7%** | 5.2% |
| wrongNNUE_02_d9 | 6.94% | 4.19% | 2.45% | **10.1%** | 11.0% |

**Where the overlap is.** In the Lc0-derived files that contain openings (`T60T70wIsRightFarseer`,
`farseerT74/75/76`, `training_data_pylon`) it is the opening: 96–98% of fullmove 1–5 positions and 44–59% of
fullmove 6–10 positions already occur in the corpus, falling to 0–2% in the middlegame and rising again to
12–13% in long endgames (fullmove > 60). `fishpack32` and `test80-2022-08` have almost no opening positions,
so their overlap is different. In the SF-generated files there are no opening positions to overlap; their
2–5% is concentrated in long endgames (6–26% in the > 60 buckets).

The proxies add only 0.1–1.0 pp, so the 0.73B unmeasured corpus positions should not change the picture.
*[Correction 2026-11-29: of these 0.73B, only fishnet 2025-01 (0.44B) was not local. The Lichess shards
(0.29B) were local but only three were compared. G2 measured the two pilot files against all of it exactly;
see the correction note above.]*

**Between files.** No file is materially contained in another. With each file's eight ranges covering ~1.1%
of it, every pair's containment estimate is ≤ 0.025 (≤ 2.5%). The farseer family shows slight mutual
similarity (1.5–1.7%), and `wrongNNUE_02_d9` shows 1.6–2.5% against the Lc0-derived files, consistent with
being a derived hard-position subset. Each file is effectively its own data.

**New distinct positions.** Per file, total × keep × (1 − exact overlap) × within-file distinct share:

| file | new distinct (estimate) |
|---|---:|
| T60T70wIsRightFarseer | 8.7B |
| data_pv-2_diff-100_nodes-5000 | 7.5B |
| dfrc_n5000 | 8.9B |
| farseerT74 | 5.3B |
| farseerT75 | 12.4B |
| farseerT76 | 1.6B |
| fishpack32 | 1.9B |
| multinet_pv-2_diff-100_nodes-5000 | 6.8B |
| nodes5000pv2_UHO | 10.0B |
| test80-2022-08 | 2.4B |
| training_data_pylon | 3.9B |
| wrongIsRight_nodes5000pv2 | 1.7B |
| wrongNNUE_02_d9 | 1.4B |
| **total** | **≈ 72.5B** (upper bound; cross-file duplication ≤ 2.5%) |

The pilot needs ~1.2B of those, not 72B.

## 5. Conversion compatibility and realistic acquisition costs

* The existing `tools/binpack/binpack2nexarch` reads all 13 files (same binpack format, ~1 MiB chunks, no
  zstd). No code change.
* Our filter (`filter=1`) keeps 65–77% per file. The earlier conversions of `fishpack32` and the
  `farseerT76` prefix used `filter=0`, so they are not consistent with the T80 corpus convention. They
  would need re-conversion (or an explicit decision to keep check/capture positions) before use.
* Density is 2.18–3.10 bytes/position. The range method was validated on `farseerT76`, where the full
  conversion recorded 2,670,753,043 positions and the sample estimates 2,670,606,464 (−0.005%).
* **Storage.** Full conversion at 32 B/position is ~2.6 GB per billion positions. The whole collection
  after filtering is ≈ 2.6 TB. A 1.2B pilot is ≈ 38 GB.
* **Disk.** The laptop has 40 GB free, so a 1.2B pilot does not fit locally alongside everything else.
  Convert on Kaggle (or one file at a time with a small `every`).
* **Download.** The two pilot files are 13.1 GB. Full collection 287.1 GB.
* **No relabelling** for the pilot; one SF19 calibration pass (15k positions, ~3 min CPU at the measured
  99 positions/s) and the A/B training run (GPU) are the real costs.

## 6. Licensing

* All 13 files are under the ODbL (card `license: odbl`). The contents are Lc0 training data (ODbL/DbCL
  upstream) and Stockfish self-play data.
* The converted shards would be a Derivative Database. Private use carries no share-alike obligation; a
  released network would need an ODbL notice, the shards would have to be offered under ODbL, and the
  conversion method must be published. This is the same pattern already documented for T80 in
  `THIRD_PARTY.md`, `CREDITS.md` and `docs/data-sources.md`.
* `docs/data-sources.md` currently says ingestion is "blocked by redistribution terms". The audit found no
  term beyond the ODbL share-alike that already applies to T80; the blocker should be re-worded as a
  labelling/attribution obligation rather than a prohibition.
* `vondele/master-binpacks_relabel` (the relabelled versions) declares no licence. If it is ever used, the
  ODbL share-alike of the underlying database still applies; ask the uploader before relying on it.
* Kaggle licence field: the card declares ODbL only, so `ODbL-1.0` is the safer label; `DbCL-1.0` (used for
  T80) would also keep the database ODbL.

## 7. GO / NO-GO and pilot design

**GO — small, bounded pilot, Stockfish-generated files only.**

Scope (counts are post-filter, `every` chosen to land on them):
- `wrongIsRight_nodes5000pv2`: 0.5B positions (every=5, ~16 GB);
- `data_pv-2_diff-100_nodes-5000`: 0.5B positions (every=21, ~16 GB);
- `nodes5000pv2_UHO`: 0.2B positions (every=69, ~6 GB);
- total ≈ 1.2B positions, ≈ 38 GB `.bin`.

Gates, in order:
1. **SF19 calibration.** Grade 5,000 positions per file at 20k nodes; fit a per-file calibration and confirm
   the scale is sane (slope vs raw score near 1 after calibration, no clipping at ±32,000).
2. **A/B training.** Corpus vs corpus + the 1.2B slice, fixed steps, judged by match play. This is the only
   way to verify strength, and it needs GPU time (not launched here).
3. **Do not proceed** if the calibration is unstable or the A/B is flat.

**Why these three files and not the whole SF set.** They are the three Stockfish self-play sets with 5000-node
labels and low overlap. `wrongIsRight` adds the hard-position endgame subset (62.5% ≤ 12 pieces; White wins
18.5%, draws 63.7%, Black 17.8%). `data_pv-2_diff-100` and `nodes5000pv2_UHO` add late-middlegame material
(47% ≤ 12 pieces; White wins 41%, draws 47%, Black 12%, so they are White-favouring like the UHO book).
Together they cover both the endgame and the decisive-middlegame gap. `multinet` is the same recipe as
`data_pv-2`; one of the two is enough for a first test.

Explicitly **not** in the pilot:
- the Lc0-derived files (redundant with T80);
- `fishpack32` and `wrongNNUE_02_d9` (label/result problems);
- `dfrc_n5000` (variant);
- the full 287 GB.

## 8. Honest assessment

The strongest signal here is composition, not volume:
- the SF files are late-game and decisive, which the corpus is not;
- they overlap the corpus by 2–5%;
- they are cheap.

The weak point is label quality: 5000-node Stockfish evaluations from 2021, at a scale that needs its own
calibration, and Stockfish itself now relabels these positions with an Lc0 net before training. The pilot
is worth one bounded test because the endgame gap is measured and this is the only new source that targets
it. It is not worth scaling before the A/B result.

## Confirmed, estimated and assumed

**Confirmed (measured or read here):**
- Repository, revision, 13 files, 287,102,341,739 bytes, ODbL, LFS sha256s, ~1 MiB chunks.
- All 13 files decode with the existing converter; filter keep rates 65–77%.
- Per-file composition: fullmove and piece distributions, W/D/B, score distributions, draw rates by score.
- Exact corpus overlap: 1.7–21.3% depending on file; SF files 2.2–5.2%.
- Cross-file containment ≤ 2.5%.
- UHO 8-move book presence: 0–7 of 8,533 book positions in any file.
- The upstream documentation (wiki, linrock page, `threats.yaml`).

**Estimated:**
- Position counts per file (bytes/position from eight 4 MiB ranges each; validated to −0.005% on
  `farseerT76`).
- New distinct positions (≈ 72.5B total; per-file figures in §4).
- The effect of the 0.73B non-local corpus positions (proxies suggest < 1 pp). *[Correction 2026-11-29:
  only fishnet 2025-01 (0.44B) was non-local; Lichess was local. For the two pilot files the complete corpus
  has since been measured exactly; see the correction note in §4.]*

**Assumptions / not verified:**
- The provenance of each file (from the wiki and linrock's page, not from the files themselves).
- That SF 5000-node labels are usable at all for Nexarch (the pilot's calibration and A/B test exist to
  check this).
- The `wrongNNUE_02_d9` result field's meaning.
- The ODbL reading (not legal advice).

## Reproduction

```bash
bash experiments/mb-audit/sample_mb.sh                      # 13 files x 8 ranges, counts + samples
bash experiments/mb-audit/overlap_passes.sh                 # exact T80 corpus regeneration + local corpus, streamed
.venv/bin/python -I experiments/mb-audit/analyze_mb.py ~/.cache/nexarch-mb-audit/work \
    ~/.cache/nexarch-mb-audit/work/tree.json experiments/mb-audit/results.json nets/t80-calibration.json
.venv/bin/python -I experiments/mb-audit/contain_mb.py ~/.cache/nexarch-mb-audit/work \
    ~/.cache/nexarch-mb-audit/ranges ~/.cache/nexarch-binpack/build/binpack2nexarch experiments/mb-audit/containment.json
```

Wall time: sampling 3m34s; overlap passes 9m40s (three T80 months in parallel); analysis 1m37s;
containment 32s. Logs are in `experiments/mb-audit/logs/`.

## Method notes and corrections

* **Reading a binpack as flat 32-byte records is wrong.** Binpacks are delta-encoded. The first containment
  attempt read the range files directly and produced an all-zero matrix. The corrected script converts each
  range through `binpack2nexarch` before matching. The numbers in §4 are from the corrected run.
* **FEN packer validation.** `mb_fen.py` reproduces the converter's placement, piece codes and side to move
  exactly on 5,000 FENs (`check_fen_packer.py`). The score field differs only because the FEN dump prints
  the score from the side to move while the record stores it from White's view.
* **Result perspective.** Checked as described in §3; the raw result byte is White-relative in every source.
* **Lichess was local (correction, 2026-11-29).** All 20 Lichess-evals shards were already local. Only three
  were compared, as a proxy. The 20 shards were later verified byte-for-byte against the Kaggle archive. The
  correction note in §4 gives the exact figures; the conclusions are unchanged.

## Temporary files created by this audit (not deleted)

| Path | Size | Note |
|---|---:|---|
| `~/.cache/nexarch-mb-audit/ranges/` | 1.1 GB | 104 range downloads and cut chunks, 13 concatenated range binpacks |
| `~/.cache/nexarch-mb-audit/work/` | 992 MB | samples, fingerprint set, overlap `.npz`, T80 corpus samples, logs |
| `~/.cache/nexarch-mb-audit/cards/` | 24 KB | API metadata, tree, commits, README |
| `/tmp/opencode/mb-test.bin` | 194 MB | converter output from one range file (containment debugging) |
