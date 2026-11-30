# Gen 5 — Lc0 T91 filtered binpacks: pre-acquisition audit

Date: 2026-11-29. Dataset: [`adamtwiss/t91-binpacks-filtered`](https://huggingface.co/datasets/adamtwiss/t91-binpacks-filtered)
at revision `71c0e79b934bd5f05e52119607e22a1c8d377bc4`.

**Read-only audit.** No ingestion, no training, no GPU, no SF19 runs, no changes to tracked files, nothing
committed. T91 bytes fetched: the March file in full (1.41 GB, kept to verify one month exactly), the first
128 MiB of January, and 16 × 6 MiB HTTP range samples (96 MiB). That is ~1.65 GB (13%) of the 12.62 GB dataset.
T91 was never converted in full: full passes only streamed through counters and fingerprint matching. The
same applies to T80, which was regenerated as a stream to measure overlap; no converted output was written.
Scripts, logs and all numbers are in `experiments/t91-audit/` (`results.json`).

## Verdict: NO-GO for a T91 pilot

1. **The publisher's own matched training experiments are negative.** At equal trainable positions, this dataset
   trained nets **64.2 ± 16.2 and 99.6 ± 21.0 Elo weaker than filtered T80**, under two recipes, both
   replicated. Its filter cost a further **17.9 ± 9.1 and 22.0 ± 10.0 Elo** against the same months
   unfiltered. The card says: *"We would not recommend substituting this for known-good training data."*
   These are the publisher's claims (Coda engine, small SB100 nets) and were not reproduced here. They are
   still the only strength evidence that exists, and they point the wrong way.
2. **Both pre-registered gates in `GEN5-NEXT-DATA-SOURCES.md` fail.**
   - *Overlap < 10%:* measured overlap with the exact Gen 5 corpus is **20.4–20.7%** of T91 trainable
     records.
   - *Score distribution comparable with T80:* it is not. T91 games end **77–78% drawn vs 54–55%**.
     Near-level positions (|s| ≤ 50) are drawn **99.0% vs 73.5%** of the time. Decisive labels are much
     thinner (p95 +910…+1,136 vs +5,123…+5,321 raw cp).
3. **The harmful filter cannot be undone.** Marked positions carry `VALUE_NONE`; their original scores are
   gone. The quiet positions the card blames for the filter loss can only be recovered from the 202 GB raw
   set, and the card attributes most of the gap to the corpus, not the filter.
4. **Strength can only be verified with a training A/B.** That needs GPU time, which is the scarce resource
   (h1024 alone needs ≥ 675 min).

Compatibility and licensing are not the problem: the converter reads T91 unchanged, labels are on T80's
scale, and ODbL is manageable. The problem is the expected strength value.

My earlier ranking of T91 first in `GEN5-NEXT-DATA-SOURCES.md` was based on a truncated read of the card,
which missed the "Does the filtering help?" section. That ranking is withdrawn by this audit.

## 1. Upstream verification

| Item | Result |
|---|---|
| Repository / revision | `adamtwiss/t91-binpacks-filtered` @ `71c0e79b…`; created 2026-08-04, last modified 2026-08-07 |
| Licence tag | `odbl`; card: "Released under ODbL, matching the source dataset" |
| Size | 5 binpacks, 12,617,271,083 bytes (12.62 GB); plain binpack, **not** zstd |
| Checksums | `MD5SUMS.txt` at the pinned revision; March downloaded in full, `md5sum` = `1dee92ab4a1a01d780d1e4b3618c6f89` ✔ |
| March counts | full-file pass: **496,443,532 positions, 143,815,035 marked**, both exactly as on the card ✔ |
| Other months | 4 × 6 MiB range samples each, cut to complete chunks (`extract_chunks.py`); see table |
| Source chain | Lc0 T91 self-play → `xushawn/t91-binpacks-raw` (the card's link now redirects to `xushawn/t91-binpacks-raw-old`: ODbL, 202.3 GB, created 2026-06-22, README is licence front matter only) → `minimize_binpack` + `filter_335a9b2d8a80` from `linrock/Stockfish` `nnue-data-v7-3072` @ `d7e1fcd1b0` (stated, not rebuilt here) |
| Coverage | Jan–May 2026 only; the card says Nov–Dec 2025 and Jun 2026 exist elsewhere (`jshriver/t91-binpacks`, no licence declared) |

| Month | Bytes | LFS sha256 (prefix) | Card positions | Card marked | Range estimate (bytes/pos → positions) | Range marked |
|---|---:|---|---:|---:|---|---:|
| Jan | 5,580,345,401 | `4de399c711b6baba` | 1,962,156,826 | 31.08% | 2.8400 → 1,964.9M (+0.14%) | 31.00% |
| Feb | 2,686,420,863 | `0994dd138e1fae19` | 948,142,971 | 31.01% | 2.8376 → 946.7M (−0.15%) | 31.04% |
| Mar | 1,412,310,953 | `c4df1f5dd08e9113` | 496,443,532 | 28.97% | 2.8442 → 496.6M (+0.02%) · **exact: equal** | 28.98% · **exact 28.97%** |
| Apr | 1,202,786,867 | `d7276eff6f33b34a` | 422,847,598 | 28.91% | 2.8503 → 422.0M (−0.20%) | 28.97% |
| May | 1,735,406,999 | `60bafeff766f63a4` | 609,640,539 | 31.11% | 2.8483 → 609.3M (−0.06%) | 31.11% |

The range method was validated on March, where the full file gives the true values. It reproduced the
marked rate to 0.01 pp and bytes per position to 0.03%. On every month it agrees with the card within 0.2%
on position counts and 0.08 pp on marked rate. The card's own figures add up: 4,439,231,466 − 1,359,644,923
= 3,079,586,543.

## 2. Is "3.08B trainable" supported?

**Yes, as the card defines it (total − marked).** For Nexarch the useful number is smaller:

| Step | Positions | Basis |
|---|---:|---|
| Card "trainable" | 3,079,586,543 | card; exact for March |
| After our converter's filter | **≈ 3.074B** | Mar exact (349,534,911); Mar/Apr keep 0.62–0.63% unmarked capture/promotion/en-passant moves that our filter drops; Jan/Feb/May have none (0 in ~7.4M sampled positions each); in-check positions are already marked everywhere (0 found) |
| Not already in the Gen 5 corpus | **≈ 2.44B records** | 20.4–20.7% exact overlap (§4) |
| **New distinct positions** | **≈ 2.3–2.4B (estimate)** | March measured: 272.9M distinct new out of 349.5M kept (78.1%); 5-month extrapolation 2.37–2.40B, see §4 |

The difference between Jan/Feb/May and Mar/Apr matches the card's note that Mar/Apr were filtered *before*
minimising. Trainable counts are unaffected, but the files are not byte-comparable with the other months.

## 3. Pipeline compatibility (changes identified, none made)

**`tools/binpack/binpack2nexarch.cpp`: works unchanged.**
- It reads T91 `min-v2.v6` binpacks, built against nnue-pytorch `aa7f4818`.
- It skips `VALUE_NONE` correctly: the March marked count is exact.
- Throughput is 11.0M positions/s (all of March in 45 s).
- **Caveat found:** `max=` stops *reading* once `max` positions are kept (line 93), so `max` samples are file
  heads. Never use `max` for representative samples. Use `every=` without `max`.
- The 2026-11-24 change only added `filter=` (default 1). The regenerated T80 streams matched the corpus
  counts exactly (236,453,680 / 425,309,969 / 538,931,679).

**`tools/rescale_scores.py`: no code change needed.** It already takes `--calibration`.
- It would need a **new `nets/t91-calibration.json`**, made the same way as T80's: about 30,000 random T91
  positions graded by SF19 at 20k nodes. The T80 calibration took 0.08 h on 6 workers.
- Reusing `nets/t80-calibration.json` is unvalidated. Shared positions agree in raw scale (§5), but they are
  openings and late endgames; no middlegame position is shared, so there is nothing to check the middlegame
  calibration against.

**`kaggle/prepare-t80.sh` is T80-specific.** A T91 variant would need these changes:
- URL `linrock/test80-$YEAR/resolve/main/…zst` → `adamtwiss/t91-binpacks-filtered/resolve/71c0e79b…/test91-2026-$MONTH-69gb6p.min-v2.v6.binpack`.
  Pin the revision, not `main`.
- No zstd: drop `zstd -tq` and `zstd -dc`, pass the file to the converter directly, and verify with
  `md5sum -c` against `MD5SUMS.txt`.
- Rename `data/lc0/t80-*` → `t91-*` and `nexarch-t80-*` → `nexarch-t91-*`. Rewrite the `LICENSE` text and
  description for the T91 chain (§7).
- Call `rescale_scores.py --calibration nets/t91-calibration.json`. The script currently relies on the T80
  default.
- Disk: at `every=1`, January alone is 1.35B × 32 B = 43 GB, about the free space now. Use `every ≥ 2` or
  convert on Kaggle.

**Trainer (identify only).**
- T91 result labels are almost a deterministic function of the eval: 99% draws at |s| ≤ 50. With the default
  `--wdl 0.5`, half of each T91 target would come from these results, so a per-source WDL weight would need
  thought.
- An exact corpus dedupe would need a fingerprint set of the 2.04B corpus (16 GB as uint64), which does not fit
  in this machine's RAM without sharding. A `fullmove > 10` cut is a cheap proxy: it removes ~70% of the
  overlap, but also ~4% of all records that are new (§4).

## 4. Overlap with T80 and the rest of the corpus (fingerprints)

**Method.**
- The key is the one from `tools/audit_holdout.py`: piece placement + side to move.
- **T80 was compared exactly.** The corpus T80 positions were regenerated from the local sources with the same
  converter and `every` (Jan 10, Feb 5, Mar 5) and matched the logged corpus counts exactly.
- Self-play (83,101,759) and graded g3 (33,516,621) were compared from the local corpus files.
- These exact comparisons cover 1.317B of the 2.043B corpus.
- The fishnet 2025-01 and Lichess-evals corpus files are not local. Proxies were used: fishnet 2024-07
  (342.5M, same pipeline, a different month) and the first three Lichess-evals shards (34.6M of 289.8M).
- Representative T91 samples: every 1000th position of all of March (348,904 kept), plus every 10th position
  of the range samples of the other months (510–524k each).

> **Correction (2026-11-29, made after this audit).** The statement above that the Lichess-evals corpus
> files are not local is wrong.
> - **What was local.** All 20 Lichess-evals corpus shards were already on disk when this audit ran:
>   `data/lichess/lichess-data_0000.bin` … `lichess-data_0019.bin`, 289,759,105 records, dated 2026-11-22.
>   Only the fishnet 2025-01 file (435,613,130 records) was not local.
> - **Verification.** During G2 of the master-binpacks pilot, all 20 shards were verified byte-for-byte
>   against Kaggle. Each local shard's SHA-256 equals that of the matching member of the
>   `nexarch-lichess-evals` dataset archive, and the archive's MD5 equals the server ETag
>   `45ce94763b2329e70e62bfb08aa86c37` (`experiments/mb-pilot/g2/verify.json`).
> - **What stays unchanged.** The measurements in this report were made exactly as described, with the
>   first three shards as the Lichess proxy, and are left as they are. T91 was not re-measured against all
>   20 shards.
> - **Effect on the conclusions: none.** The original conclusions stand.
>   - The overlap gate already fails on the exact T80/self-play/g3 comparison alone (20.4–20.7% against a
>     < 10% gate).
>   - Comparing more Lichess shards could only add overlap.
>   - For two master-binpacks files, the three-shard proxy found about a third of the Lichess overlap that
>     all 20 shards show (`experiments/GEN5-MB-PREACQUISITION-AUDIT.md`, §4). The Lichess part of the
>     "+ proxies" column below is therefore probably an underestimate. The fishnet part uses a different
>     month and can err in either direction.

Share of T91 records whose position is already present:

| T91 sample | T80 Jan | T80 Feb | T80 Mar | any T80 | self-play | graded g3 | **exact corpus (any)** | + proxies |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Jan | 16.7% | 18.1% | 18.6% | 20.6% | 0.82% | 0.52% | **20.7%** | 20.9% |
| Feb | 16.7% | 18.1% | 18.6% | 20.6% | 0.88% | 0.55% | **20.7%** | 21.0% |
| Mar | 16.6% | 17.9% | 18.5% | 20.4% | 0.87% | 0.57% | **20.5%** | 20.8% |
| Apr | 16.6% | 17.9% | 18.5% | 20.4% | 0.90% | 0.58% | **20.5%** | 20.7% |
| May | 16.4% | 17.8% | 18.4% | 20.3% | 0.87% | 0.53% | **20.4%** | 20.7% |

The proxies overlap T91 by 10–11% on their own but add only 0.2–0.3 pp to the union, so almost everything
they share with T91 is already in T80. The unmeasured 0.73B corpus positions should therefore add under 1 pp
(estimate). *[Correction 2026-11-29: of these 0.73B, only fishnet 2025-01 (0.44B) was not local. The Lichess
shards (0.29B) were local but only three were compared; see the correction note above. The estimate was not
re-measured.]*

**Where the overlap is** (March, exact corpus; Jan/Feb/Apr/May agree within ~3 pp per bucket):

| fullmove | share of T91 records | overlap in bucket | mean multiplicity within March |
|---|---:|---:|---:|
| 1–5 | 9.9% | **97.4%** | 71,778 |
| 6–10 | 8.8% | **54.7%** | 50.9 |
| 11–15 | 7.9% | 11.0% | 2.39 |
| 16–20 | 7.5% | 1.2% | 1.10 |
| 21–60 | 43.8% | 0.0–0.4% | 1.02–1.05 |
| 61–100 | 13.6% | 9.1% | 1.96 |
| > 100 | 8.5% | **44.8%** | 10.0 |

About 70% of the overlap is in the opening (fullmove ≤ 10) and about 25% in long endgames (fullmove > 60).
The middlegame is effectively new.

**Distinct new positions.**
- **March, measured:** a Horvitz–Thompson estimate over the spread sample, with each sampled position's
  multiplicity taken from a full-March pass. 291.1M distinct among 349.5M kept, and 80.2% of sampled
  positions occur only once. **272.9M distinct positions (78.1% of kept) are not in the exact corpus.**
- **Five months, estimated:** across months, only 1.1% of the other months' non-corpus records also occur in
  March. That gives **2.37–2.40B** new distinct positions. Repetition between the four non-March months was
  not measured, so read it as **≈ 2.3–2.4B**.

## 5. Label semantics and score distribution vs T80

**What the labels are.**
- Both sources are Lc0 self-play: T91 from Jan–May 2026, T80 from Jan–Mar 2024. In both, the converted
  binpack score comes from Lc0 search Q.
- Neither card documents the T91 self-play settings (visits, temperature, resign or adjudication), so they are
  **unknown**.
- The file suffixes `69gb6p` / `2tb7p` are not documented. Exact-zero rates by piece count show the **same**
  step at ≤ 6 pieces in both sources and no 7-piece step in T80:

  | pieces | T91 exact zeros | T80 exact zeros |
  |---|---:|---:|
  | 4 | 71.6% | 65.8% |
  | 6 | 57.0% | 52.6% |
  | 7 | 28.7% | 22.8% |
  | 9 | 9.2% | 4.8% |

  So no label difference is attributed to tablebase rescoring.
- **Same scale on shared positions.** There are 299,496 positions present in both the full March T91 stream
  and the T80 corpus, comparing per-position means. Pearson 0.990, Spearman 0.978, median |Δ| 3 cp, mean
  Δ −5.3 cp, OLS slope 0.965 (both within ±600), 100% sign agreement where both |s| ≥ 30
  (n = 101,678). The Q→score conversion therefore appears identical. However, these positions are 59%
  fullmove ≤ 10 (median fullmove 8).

**Distribution.** Raw converter cp, White's view, our filter applied. T91 is the five-month range; T80 is the
three corpus months, each a systematic sample of about 300k records.

| | T91 2026 (5 months) | T80 2024 corpus (3 months) |
|---|---|---|
| std | 3,088–3,239 | 3,720–3,726 |
| \|s\| ≤ 20 / ≤ 50 / ≤ 100 | 45.7–46.7% / 61.6–62.7% / 72.7–73.7% | 39.3–39.8% / 56.4–56.8% / 68.3–68.6% |
| \|s\| > 300 / > 500 / > 1000 | 13.9–14.7% / 11.4–12.2% / 9.3–10.0% | 16.4–16.5% / 13.3–13.4% / 11.1–11.3% |
| p5 / p95 | −954…−648 / +910…+1,136 | −1,686…−1,419 / +5,123…+5,321 |
| at the ±12,800 cap | 2.7–3.1% | 2.4% |
| results W / D / B | 11.6–11.9 / **77.1–78.0** / 10.4–11.1% | 23.7–24.0 / **54.5–54.9** / 21.4–21.5% |
| draw rate at \|s\| ≤ 50 / 51–150 / 151–300 | **98.9–99.1%** / 88.4–88.9% / 19.4–20.7% | **73.4–73.7%** / 58.9–59.4% / 24.6–24.8% |
| \|s\| > 300: result agrees / drawn / opposite | 99.4–99.6% / 0.4–0.6% / 0.03–0.09% | 98.4–98.5% / 1.3–1.4% / 0.22–0.26% |
| logistic expected-score scale k | 137.6–139.2 cp | 133.0–134.5 cp |
| exact 0, > 7 pieces (spike vs ±1 cp) | 4.0–4.3% (2.1–2.2×) | 2.4–2.5% (2.0×) |
| 0 with a decisive result, > 7 pieces | 0.02–0.03% | 0.35–0.38% |

**How to read it.**
- The expected score per centipawn is about the same in both (k ≈ 138 vs ≈ 133).
- T91 games are far more deterministic: equal positions are almost always drawn and large evals almost
  never fail. The result target therefore adds little beyond the eval, and the corpus is draw-heavy.
- T91 labels are more compressed. Run through the T80 calibration, T91 gives std 413 vs 419–424,
  |s| ≤ 50 66.0% vs 60.4–60.8%, |s| > 500 7.5% vs 9.8–9.9%, p95 +382 vs +547…+550.
- These are descriptive differences that are consistent with the card's weaker-net result, but they do not
  prove it.
- **Placeholder zeros.** The card claims T91 has fewer than T80 (0.00009% vs 0.00378%). Our looser proxy
  (score 0 with a decisive result) agrees in direction: 0.02–0.03% vs 0.35–0.38%.
- The five T91 months are statistically consistent with each other. This supports the card's uniformity claim
  but does not test it.

## 6. Positional diversity

| | T91 March (spread) / five months | T80 corpus (3 months) |
|---|---|---|
| distinct positions at equal n = 295,568 | 94.8% | 93.8% |
| distinct pawn structures, same n | 72.6% | 70.0–70.3% |
| distinct fullmove-5 / -8 / -12 positions at equal k (6,126 / 5,500 / 4,934) | 89.1–91.1% / 98.7–99.1% / 99.9–100% | 86.0–87.4% / 98.1–98.3% / 99.8–99.9% |
| fullmove median; ≤ 10; > 60 | 32–33; 18.2–18.7%; 22.0–23.2% | 31; 19.9–20.0%; 21.4–21.5% |
| mean pieces; 30–32 pieces; 2–6 pieces | 18.7–18.9; 20.9–21.6%; 13.2–14.1% | 19.0; 22.7–22.8%; 14.0–14.1% |
| both queens on; no queens | 50.3–51.4%; 43.1–44.1% | 51.2–51.5%; 42.3–42.6% |
| material imbalance ≥ 3 pawns | 8.5–9.1% | 10.8–11.0% |

T91 is marginally more diverse in openings and pawn structures, has the same phase mix, and has fewer
imbalanced positions. Diversity is not a reason to take it, and not a reason against.

## 7. ODbL obligations (if T91 were ever used)

This is my reading of the ODbL 1.0 text, not legal advice.

**Licence chain.**
- Lc0 states: *"This collection of training data for Leela Chess Zero is made available under the Open
  Database License … Any rights in individual contents of the database are licensed under the Database
  Contents License"* (`storage.lczero.org/files/training_data/LICENSE.txt`).
- Both `xushawn/t91-binpacks-raw-old` and this dataset declare `odbl`.

**Obligations.**
1. **The converted shards are a Derivative Database** (§1.0: "any … alteration"). Sampling, filtering,
   rescaling and format conversion all qualify.
2. **Private use carries no share-alike obligation** (§4.5c). This covers private Kaggle datasets and local
   files. An authenticated environment is allowed (§4.7c).
3. **A released network triggers obligations** (§4.4c). The derivative shards then count as Publicly Used, so
   they must be under ODbL. Under §4.6 we must also offer, free of charge, either the whole derivative database
   or **the method of making the alterations**. Publishing `tools/binpack/binpack2nexarch.cpp`,
   `tools/rescale_scores.py`, the calibration JSON and the exact parameters (revision, `every`/`offset`,
   `filter`) satisfies §4.6(b).
4. **Network notice** (§4.3). The released net needs a notice naming the database with a hyperlink, e.g.
   *"Contains information from [Filtered LC0 T91 training data](https://huggingface.co/datasets/adamtwiss/t91-binpacks-filtered),
   which is made available here under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/)."*
   `README.md` and `CREDITS.md` only carry a generic Lc0/T80 notice, so T91 would need its own entry in
   `README.md`, `CREDITS.md` and `THIRD_PARTY.md`.
5. **Publishing the converted shards** (§4.2). This requires ODbL terms, a copy or URI of the licence, and
   intact notices.
   - In Kaggle's licence list, `DbCL-1.0` means "Database: ODbL, Contents: DbCL". That matches Lc0's statement,
     so the existing T80 label is right.
   - `ODbL-1.0` means "Contents: © Original Authors" and matches the T91 card's tag.
   - Either keeps the database under ODbL. The `LICENSE` text must name the T91 chain, not linrock/T80.
6. **Combined shards.** Shards that merge T91 with other sources would themselves be derivative databases.
   Separate files in a collection are a Collective Database (§4.5a), where ODbL still applies to the T91 part.
   The corpus already includes T80 data, so this situation exists today.
7. **No DRM** (§4.7a). Do not add terms or technical measures that restrict ODbL rights.

## 8. GO / NO-GO

**NO-GO for a small T91 pilot.**

| Criterion | Status |
|---|---|
| Upstream identity, counts, checksums, licence | ✔ verified (March exactly) |
| Converter compatibility | ✔ unchanged; only the acquisition script and a calibration are needed |
| Gate: overlap < 10% | ✘ 20.4–20.7% (removable at conversion, but the gate as written fails) |
| Gate: score distribution comparable with T80 | ✘ draw-dominated, near-deterministic results, compressed tails |
| Strength evidence | ✘ the publisher's matched A/Bs: −64…−100 Elo vs T80 at equal size; filter −18…−22 Elo |
| Recoverability of the filter's damage | ✘ marked scores are overwritten; only the 202 GB raw set has them |
| Cost of verifying strength | ✘ needs a training A/B (GPU) competing with h1024 |

**What would change the decision:**
- independent evidence that T91 *added to* T80-class data (not substituted for it) improves a net; **and**
- spare GPU after the h1024 decision.

Even then, the cheapest test would be:
- March only (already local and MD5-verified), 349.5M kept positions;
- the overlap removed, using `fullmove > 10` or an exact dedupe;
- a T91 SF19 calibration;
- a fixed-step A/B, corpus vs corpus + T91 slice, judged by match play.

I do not recommend scheduling it.

**Next data step:** the next shortlist candidate (Stockfish `master-binpacks` slices) should get the same
pre-acquisition audit before any download. It should cover card claims and published A/B evidence, exact
corpus overlap, and label semantics. Some T80 Aug 2022 data is inside it.

## 9. Corrections to earlier in-session numbers

Earlier samples were taken with `max=`, which stops reading at the cap (§3), so they were file heads.

| Earlier statement | Correction |
|---|---|
| T91 overlap with T80 10.41% (Jan) / 10.05% (Mar) | Compared against the T80 Jan head only, using head-only T91 samples. Exact corpus overlap is **20.4–20.7%** |
| Opening uniqueness at fullmove 5: T91 ~92% vs T80 49.7% | Unequal sample sizes, and the T80 sample was a contiguous head. At equal k: **T91 89–91% vs T80 86–87%** |
| `jan-full-sample.bin` is "every 1000th of full Jan 2024" | It covers only the first 446,385,001 of 3,511,635,808 positions (12.7%). Superseded by the corpus-exact streams |
| T91 Mar "every=200, 300k" sample | Covered the first 84,965,201 of 496,443,532 positions. Superseded by every=1000 over the whole file |
| T80 head statistics (mean +71.3, std 3,699, W/D/B 24/54/22) | Corpus-representative: mean +57.6…+66.5, std 3,720–3,726, W/D/B 23.7–24.0 / 54.5–54.9 / 21.4–21.5 |

## Confirmed, estimated and assumed

**Confirmed (measured or read here):**
- Card metadata, revision, file sizes and MD5/sha256.
- March counts (exact) and range estimates for the other months.
- Converter compatibility and speed, and the exact reproduction of the T80 corpus.
- Overlap fractions against T80, self-play and graded g3.
- March multiplicities and new distinct positions (statistical estimate from a 348,904-position sample).
- All score, result and diversity statistics on the samples.
- The same-position label comparison, the licence texts, and Kaggle's licence identifiers.

**Estimated:**
- Five-month new distinct positions, ≈ 2.3–2.4B.
- Our-pipeline trainable total, ≈ 3.074B (April from ranges).
- Overlap with the 0.73B corpus positions not available locally, < 1 pp (proxy-based). *[Correction
  2026-11-29: only fishnet 2025-01 (0.44B) was not local. Lichess (0.29B) was local but only three of its 20
  shards were compared; see the correction note in §4.]*
- Month-level statistics from 4 × 6 MiB ranges per month.

**Assumptions / not verified:**
- The publisher's training results (not reproduced).
- The processing chain and binary (not rebuilt).
- T91 self-play settings (unknown).
- That the T80 calibration does not transfer (untested without SF19 grading).
- The ODbL interpretation (not legal advice).

## Reproduction

```bash
bash experiments/t91-audit/sample_t91.sh      # range samples + March spread sample (needs mar.binpack)
bash experiments/t91-audit/overlap_passes.sh  # exact T80 corpus regeneration + local corpus files, streamed
.venv/bin/python -I experiments/t91-audit/analyze.py ~/.cache/nexarch-t91-audit/work nets/t80-calibration.json experiments/t91-audit/results.json
```

Wall time: the samples take 1–2 min; the overlap passes took 7 min 52 s (three T80 months in parallel); the
analysis takes 45 s. Logs are in `experiments/t91-audit/logs/`.

## Temporary files created by this audit (not deleted; awaiting your decision)

| Path | Size | Note |
|---|---:|---|
| `~/.cache/nexarch-binpack/t80/jan-full.binpack` | 9.18 GB | decompressed copy of the local T80 Jan `.zst`, which stays; no longer needed |
| `~/.cache/nexarch-binpack/t80/jan-full-sample.bin` | 9.6 MB | superseded head sample |
| `~/.cache/nexarch-t91-audit/mar.binpack` | 1.41 GB | full T91 March, MD5-verified |
| `~/.cache/nexarch-t91-audit/jan-head.*`, `mar-sample.bin` | 144 MB | superseded head samples |
| `~/.cache/nexarch-t91-audit/ranges/` | 322 MB | range downloads and cut chunks |
| `~/.cache/nexarch-t91-audit/work/` | 797 MB | samples, fingerprint set, overlap `.npz`; needed to re-run `analyze.py` |
