# Gen 5 — master-binpacks pilot execution plan (100M positions)

Date: 2026-11-29. **Planning only.** No download, conversion, deduplication, training or commit has been
started. This document is the approval request; acquisition begins only after explicit approval.

> **Status 2026-11-30.**
> - The plan was approved. G1–G4 were executed and accepted; see the "As executed" notes in §3, §5 and §6.
> - The A/B (G5) is prepared in `experiments/gen5-ab/` but has not been run or authorized.
> - Nothing is committed.

Scope approved in principle: **`wrongIsRight_nodes5000pv2` (primary) + `nodes5000pv2_UHO` (secondary)**,
100M new distinct positions. `data_pv-2` is excluded. The full 1.2B proposal is not acquired.

## 1. Sources, split and rationale

| | wrongIsRight | nodes5000 |
|---|---|---|
| file | `wrongIsRight_nodes5000pv2.binpack` | `nodes5000pv2_UHO.binpack` |
| size | 7,319,926,088 B | 40,292,454,358 B |
| LFS sha256 | `54cbbfaf528df4c0198f4788823512c0c2dbba2913075c4022992c74247a9e8e` | `7a80e6d233d4df954e162e0d992b768bf1799154289f08299735ddd1ba2bdc34` |
| total positions (est.) | 2.36B | 13.80B |
| keep after our filter | 75.7% | 73.7% |
| exact corpus overlap | 4.7% | 2.2% |
| ≤ 12 pieces | 62.5% | 47.1% |
| result mix (W/D/B) | 18.5 / 63.7 / 17.8 | 40.9 / 47.6 / 11.5 |
| label CV MAE vs SF19 | 39.0 cp | 50.0 cp |
| \|Δ\| > 300 cp after calibration | 0.54% | 0.67% |

**Split: 60M wrongIsRight + 40M nodes5000.** wrongIsRight gets the larger share because it has the best
label agreement and the endgame-heavy composition the pilot is testing. nodes5000 provides phase and result
balance (less draw-heavy, more White wins) and guards against overfitting to one selection rule.
`data_pv-2` is excluded: its raw endgame MAE was 156–234 cp and 9.9% of positions differed from SF19 by
more than 300 cp; even calibrated it remained the weakest in the endgame (56 cp at 2–6 pieces).

## 2. Exact source verification (before any download)

- Repository: `official-stockfish/master-binpacks`, revision **`1e095a758c630bc58d0b6dac4da44fcd38ac89c2`**.
- Licence: ODbL-1.0 (converted shards stay ODbL; see §9).
- Whole-file sha256 values above are the LFS oids recorded in the audit. A range download cannot be checked
  against the whole-file digest; the acquisition script will record the HTTP `ETag`/`Content-Length` and
  verify every range starts at a valid `BINP` chunk header.
- **Extraction ranges:** 16 ranges per file, 16 MiB each (16,777,216 B), at
  `offset = floor(size * (2k + 1) / 32)`, k = 0…15. This is the same even spread the audit used, not a
  prefix. Total download 512 MiB.

| k | wrongIsRight offset | nodes5000 offset |
|---:|---:|---:|
| 0 | 228,747,690 | 1,259,139,198 |
| 1 | 686,243,070 | 3,777,417,596 |
| 2 | 1,143,738,451 | 6,295,695,993 |
| 3 | 1,601,233,831 | 8,813,974,390 |
| 4 | 2,058,729,212 | 11,332,252,788 |
| 5 | 2,516,224,592 | 13,850,531,185 |
| 6 | 2,973,719,973 | 16,368,809,582 |
| 7 | 3,431,215,353 | 18,887,087,980 |
| 8 | 3,888,710,734 | 21,405,366,377 |
| 9 | 4,346,206,114 | 23,923,644,775 |
| 10 | 4,803,701,495 | 26,441,923,172 |
| 11 | 5,261,196,875 | 28,960,201,569 |
| 12 | 5,718,692,256 | 31,478,479,967 |
| 13 | 6,176,187,636 | 33,996,758,364 |
| 14 | 6,633,683,017 | 36,515,036,761 |
| 15 | 7,091,178,397 | 39,033,315,159 |

## 2b. Range integrity — verified 2026-11-29

`experiments/mb-pilot/range_integrity_test.py` / `range-integrity.json`:

- **Local boundary test** on the T91 March binpack (1.41 GB, ~1 MiB chunks): 16 MiB windows at offsets 0, 1,
  12,345, 1,000,000, size/2 and size−16 MiB each contained 15–16 complete chunks; the extracted bytes were
  **identical to the original file at the same offsets**; each window converted to 3.93–4.01M records,
  32-byte aligned. A 64 KiB window contained no complete chunk and was rejected — the acquisition script
  retries with a larger window.
- **HTTP range test** on both pilot files, one 16 MiB range at offset 1,000,000: `content-range` and
  `content-length` correct; **`x-linked-etag` equals the published LFS sha256**; `x-linked-size` equals the
  file size; 15 complete chunks; conversion aligned (3.85M records wrongIsRight, 4.12M nodes5000).
- **LFS integrity.** HF exposes the LFS sha256 and size in `x-linked-etag` / `x-linked-size`; both match the
  audit's values, and the CDN URL is signed for the corresponding Xet object. A range download cannot
  recompute the whole-file sha256. The byte-level safe method is: stream the full file through SHA-256 while
  copying the 16 ranges, then compare the digest to the LFS oid (47.6 GB download, 512 MiB stored). G1 uses
  the metadata + chunk-structure verification; the full-stream method is available if byte-level proof is
  required.

## 3. Acquisition and conversion

1. Range-download the 32 slices, cut each to complete binpack chunks (`experiments/t91-audit/extract_chunks.py`),
   concatenate per file. A 16 MiB range yields ~5.1M (wrongIsRight) and ~5.6M (nodes5000) positions, so the
   expected total is **~170–185M** positions.
2. Convert with the existing `tools/binpack/binpack2nexarch` (`filter=1`, the T80 convention; no zstd).
3. Count positions and take a deterministic **hash-priority sample**: 72M wrongIsRight, 48M nodes5000. Each
   position gets a 64-bit hash of its fingerprint; the lowest N are kept. This is uniform, order-independent
   and reproducible.
4. Record per file: range offsets, chunk counts, positions read, filter skips, sampled count, sha256.

Outputs: `pilot-wrongIsRight-raw.bin` (72M, 2.30 GB), `pilot-nodes5000-raw.bin` (48M, 1.54 GB).

**G1 result (2026-11-29).** The 16 ranges per file yielded 80,886,135 read / 61,230,159 kept
(wrongIsRight) and 87,177,528 / 64,208,208 (nodes5000). wrongIsRight is ~2.8M short of the 60M share after
dedup; two extra 16 MiB ranges (32 MiB) at `size × 2/32` and `size × 30/32` are proposed. The 60/40 split
and 4.67% mixture are unchanged. Full report: `experiments/mb-pilot/G1-REPORT.md`.

## 4. Deduplication design (128-bit keys, verified positives)

> **As implemented (approved 2026-11-29; G2 complete).**
> - The Bloom prefilter below was replaced by an **exact pilot-side key set**: 125,182,347 distinct pilot
>   positions, with every corpus record streamed once against them.
> - The 128-bit keys are used only to find candidates. Every match is confirmed against the full canonical
>   position (24 placement bytes with zeroed padding, plus side to move). There are no Bloom false
>   positives and 0 key collisions.
> - Result: **60,000,000 + 40,000,000 unique new positions; split 60/40 achieved; mixture 4.667%.** All 13
>   independent checks pass.
> - Full report: `experiments/mb-pilot/G2-REPORT.md`. The Bloom design text below is kept for the record.

**Key.** 128-bit key from the 25-byte canonical position (24-byte placement + side to move), computed as two
independent 64-bit mixes (`h1` = the audit key, `h2` = a second mix with different constants). Castling and
en passant are excluded, consistent with the corpus audit. The 64-bit key is **not** used for dedup: at
2.14B positions its birthday bound is **0.11 expected collisions**. The 128-bit bound is **6.1e-21**. The
full 25-byte key is available as an optional final check on every match.

**Bloom prefilter.** 4 GiB (2^35 bits), 12 hashes, over the 2,042,685,943 corpus positions. Calculated
**FPR 3.1e-4**; expected false positives for 120M pilot keys **≈ 37,200**. (8 GiB would give 9.6e-8 and
~12 false positives but needs a memory-mapped filter.)

**Positives are verified, not discarded.** A Bloom hit is only a candidate. A second corpus pass recomputes
the 128-bit key and checks the candidate set; only keys present in both are dropped. The Bloom's false
positives therefore do not lose unique positions. The candidate set is dominated by true duplicates
(~5.6M at the measured 4.7%/2.2% overlap), ~90 MB as 128-bit keys.

**Procedure.**
1. Build the 4 GiB Bloom from the full corpus (stream T80, self-play, g3, fishnet, Lichess; run on Kaggle
   with the corpus attached, where the 4 GiB filter and the second pass fit in RAM/disk).
2. Stream the 120M raw pilot keys; collect every Bloom hit as a 128-bit candidate.
3. Second corpus pass: drop only candidates whose 128-bit key is found in the corpus; optional full 25-byte
   comparison for zero hash-collision risk.
4. Cross-source dedup: sort the surviving 128-bit keys (120M × 16 B = 1.92 GB); keep wrongIsRight on a
   collision.
5. Drop the 8,533 UHO book positions (128-bit keys).
6. Trim by hash priority to exactly 60M + 40M.

**Potential loss.** 0 from Bloom false positives (verified); 6.1e-21 from 128-bit collisions (0 with the
full-key check). The 60/40 split and the 4.67% mixture are unchanged.

**Evidence.** `experiments/mb-pilot/dedup_design.py` / `dedup-design.json`: collision bounds, Bloom FPR,
expected false positives, and an empirical check on 3,956,296 audit records where the 64-bit, 128-bit and
full 25-byte keys all give **3,808,300 unique positions**.

## 5. Per-file calibration and provenance

> **As executed (2026-11-29; G3 complete, accepted).**
> - Both accepted calibrations were applied unchanged with `tools/rescale_scores.py`. An independent
>   re-implementation reproduces all 100M labels; no NaN, no clipping, monotone mapping.
> - The exact rescale bound is ±2763, not ±2760; no record reaches it.
> - Spot check: 1,000 positions, stratified and independent of the calibration set. Population-weighted
>   residual MAE is **45.5 cp** (95% CI 42.7–48.5), so the gate passes.
> - By source: wrongIsRight 37.7 cp, nodes5000 **57.3 cp (CI 51.5–63.0)**, with the excess in endgames.
> - Per-shard provenance: `experiments/mb-pilot/g3/pilot-manifest.json`.
> - Full report: `experiments/mb-pilot/G3-REPORT.md`.

- Apply the accepted calibration files, one per source, **after** dedup:
  - `experiments/mb-calibration/calibration-wrongIsRight_nodes5000pv2.json`
    (sha256 `b5b9ba040dfd9737b58a3eac5b6120055dcf45159de91ff4843bffb263bf4cbf`);
  - `experiments/mb-calibration/calibration-nodes5000pv2_UHO.json`
    (sha256 `9b8707e7413be20a286a098496cc340f81ab4e8682518c7b95415691918e98af`).
- Command: `tools/rescale_scores.py --calibration <file> <shard>.bin` (the T80 calibration is **not** used).
- Record: calibration file, sha256, command, `.rescaled` marker, and the post-rescale distribution
  (mean, std, p5/p50/p95, share at the ±2760 clip).
- **Spot check:** grade 1,000 pilot positions with SF19 at 20k nodes (same config as the calibration) and
  require residual MAE ≤ 60 cp (the calibration's CV MAE was 39–50 cp; 60 cp allows sampling noise).

**Manifest per shard:** source file, revision, whole-file sha256, byte ranges, filter, sampling seed,
converter version, calibration file + sha256, dedup index version, counts before/after each step, final
sha256. This is the complete provenance.

## 6. Fixed mixture with the existing training data

> **As executed (2026-11-29; G4 complete, accepted; no training approved).**
> - The pilot mixture is pinned in `experiments/mb-pilot/g4/pilot-mixture-manifest.json`: read-only, sha256
>   `0fb64bda4a0d51ef1bbbda4ff120d3d008aa7a96e8cf575f9c95bb25e19c42cf`, mixture_id `a7123c41…`.
> - Contents: 60,000,000 + 40,000,000 = 100,000,000 calibrated positions (exactly 3/5 and 2/5), with
>   provenance, calibration identifiers and G2/G3 references.
> - `g4_verify.py` passes 25/25 checks against the actual files. These include an exact distinctness check of
>   all 100M positions and full content lineage to the G2 outputs.
> - The corpus side (2,042,685,943) is defined by count only and is not pinned.
> - Full report: `experiments/mb-pilot/G4-REPORT.md`.

- Corpus: **2,042,685,943** positions (65.4 GB), unchanged.
- Pilot: **100,000,000** positions (3.2 GB).
- Total: **2,142,685,943** (68.6 GB); pilot share **4.67%**.
- Uniform per-position sampling, **no repetition, no upweighting**, fixed shard manifest. One epoch sees the
  pilot once.
- A/B arms: **A = corpus only**, **B = corpus + pilot**; identical steps, seed, schedule and batch size; no
  configuration changes.
- The pilot's result mix differs from the corpus (wrongIsRight 63.7% draws; nodes5000 47.6% draws, 41% White
  wins). The existing default WDL setting is kept; the distribution is recorded. A per-source WDL would be a
  separate configuration change and is not part of this plan.

## 7. Frozen validation metrics and match protocol

> **As prepared (2026-11-30; nothing trained or authorized).**
> - **Evaluation set.** The A/B uses `experiments/gen5-ab/eval/eval-g5-ab.bin` instead of
>   `data/eval/eval-g5-unseen.bin`.
>   - 76 of the unseen set's positions occur in the pilot (as 85 pilot records), so they were removed. The
>     result is 201,441 positions, sha256 `b8441f46…`.
>   - `data/eval/` is unchanged.
>   - Gen 4 must be re-scored on the new set.
> - **Endgame probe.** For the endgame watch from G3 there is a frozen nodes5000 probe in
>   `experiments/gen5-ab/eval/nodes5000-endgame/`. It has 1,000 positions with ≤ 10 pieces and |label| > 300
>   cp, graded twice by SF19 with identical results.
> - **Measurement points.** The 25/50/75/100% points are the kernel's snapshots at 187,500 / 375,000 /
>   562,500 / 750,000 steps.
> - **Stage 1 files.** The files named below are on the `nexarch-search-investigation` branch, not on
>   `g5-ab`. So is the SPRT harness, `experiments/match/`.

**Frozen before training (no selection or tuning on them):**
- `data/eval/*` loss/accuracy at 25/50/75/100% of steps, for both arms.
- Phase-stratified loss (opening/middlegame/endgame), to detect endgame gains or regressions.
- The existing Stage 1 tune set at 1M nodes and the 15-position residual set (`experiments/REPORT-stage1.md`,
  `experiments/stage1/`), unchanged.

**Match protocol (pre-registered):**
- Engine: the current release binary for both arms, **not** the unmerged E2-TM patch; same binary, same
  hardware, same tablebases.
- Time control 10+0.1 s, 1 thread, 64 MB hash, 4 concurrent games.
- Openings: `openings/uho-8mvs.epd`, each opening played twice with colours reversed.
- SPRT: H0 Elo = 0, H1 Elo = +10, α = 0.05, β = 0.20, paired openings, cap 12,000 games (6,000 pairs).
  Report LLR, Elo and 95% CI.
- Decision: SPRT accepts H1 → pass; accepts H0 → fail; cap reached → pass only if the 95% CI lower bound is
  > 0, otherwise fail.

## 8. Resource estimates

> **As decided (2026-11-30).** Arm A is the h1024 run (`docs/justification-h1024.md` §9).
> - Both arms train in one Kaggle session on two T4s, 750,000 steps each.
> - Expect about 6.3 h of training and a 6.5–8.5 h session. The launcher requires 720 min of quota.
> - This replaces the training row below, and the "after the h1024 decision" scheduling here and in §12.6.

| step | estimate |
|---|---|
| download | 512 MiB (32 ranges); minutes at HF speeds |
| conversion | ~170–185M positions read, ~20 s converter time; 3.84 GB intermediate |
| dedup Bloom | 4 GiB over 2.04B corpus keys; ~15–30 min build (stream + vectorized inserts) |
| dedup verification | second corpus pass ~10–20 min; candidate set ~90 MB; cross-source sort ~10 s |
| final storage | 100M × 32 B = 3.2 GB; peak with Bloom and intermediates ≈ 8–10 GB (40 GB free) |
| training | 2 arms × ~3 h GPU ≈ 6 h (estimate; depends on steps) |
| match | 4–8 h CPU at 10+0.1, 4 concurrent games |
| total | ~10–14 h, mostly GPU/CPU; Kaggle quota 30 h/week (h1024 needs 11.25 h if launched) |

The pilot should be scheduled after the h1024 decision so both can fit the weekly quota.

## 9. Licence and publication

- The pilot shards are a Derivative Database under ODbL-1.0. Private use carries no share-alike obligation.
- If a net trained on them is released, the shards must be offered under ODbL, the net needs the ODbL notice
  naming `official-stockfish/master-binpacks`, and the conversion method must be published (the manifest and
  `tools/binpack/binpack2nexarch` satisfy the method requirement).
- The pilot manifest records the licence and the source revision; `CREDITS.md`/`THIRD_PARTY.md` would be
  updated only if the pilot is released.

## 10. Acceptance criteria (gates)

| gate | criterion |
|---|---|
| G1 sources | revision and sizes match; every range starts at a valid chunk header; ETag/Content-Length recorded |
| G2 dedup | exactly 100M unique; 0 duplicates after the 128-bit corpus verification; Bloom FPR 3.1e-4 with **all positives verified** (no unique positions lost); 0 cross-source duplicates; 0 UHO book positions |
| G3 calibration | per-file calibration applied; provenance complete; post-rescale distribution sane; 1,000-position SF19 spot check residual MAE ≤ 60 cp |
| G4 mixture | fixed manifest; 2,042,685,943 + 100,000,000; pilot share 4.67%; no repetition |
| G5 training | two arms, same steps/seed/schedule; no configuration changes; frozen validation run |
| G6 match | SPRT +10 Elo at α=0.05/β=0.20; H1 pass, H0 fail, cap pass only with CI lower bound > 0 |
| G7 licence | ODbL manifest and notice recorded |

## 11. Risks and mitigations

| risk | impact | mitigation |
|---|---|---|
| calibration tails are extrapolated beyond the graded sample | mis-scaled labels at the extremes | post-rescale distribution check + 1,000-position SF19 spot check; the calibration already covers the full file range |
| Bloom false positives | extra verification candidates, not lost positions | FPR 3.1e-4 (~37k of 120M) and **all positives verified** against a second corpus pass; only 128-bit matches are dropped |
| 128-bit key collision | a valid position could be treated as a duplicate | bound 6.1e-21 at 2.14B; optional full 25-byte canonical comparison on every match |
| 4.67% dose too small to detect | flat A/B | pre-registered dose; a 2× dose arm is a later, separate decision |
| endgame/White bias in the SF files | the net overfits to one phase/colour | 60/40 split, small share, phase-stratified validation, match |
| result-label mix differs from the corpus | WDL target shift | keep the default; record the mix; per-source WDL is a separate change |
| match-book contamination | inflated match result | drop the 8,533 UHO book positions during dedup |
| GPU quota | pilot delayed or stranded | schedule after h1024; ~10–14 h total |
| source drift | different data than audited | pin the revision and sha256; re-verify before download |

## 12. Decisions requested

1. Approve the **60M / 40M** split.
2. Approve the **512 MiB** range download and the 16-range formula in §2.
3. Approve the revised dedup design: **128-bit keys**, a 4 GiB Bloom prefilter (FPR 3.1e-4), and a second
   corpus pass that **verifies every Bloom positive**; the 60/40 split and 4.67% mixture are unchanged.
4. Approve the **4.67%** fixed mixture (no repetition).
5. Approve the match protocol (10+0.1, UHO paired, SPRT +10, cap 12,000).
6. Confirm the pilot is scheduled after the h1024 decision.

No acquisition, conversion, dedup run or training will start before that approval.
