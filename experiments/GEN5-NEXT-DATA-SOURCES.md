# Gen 5 — next data sources (ranked shortlist)

Date: 2026-11-29. **Read-only investigation. No downloads, ingestion, labelling, training or
configuration changes. Nothing committed.** The CHSM8 label-quality investigation is closed; its
artifact limitation is documented in `experiments/GEN5-CHSM8-LABEL-QUALITY.md`.

> **Correction (2026-11-29, after the T91 pre-acquisition audit):**
> - Lc0 T91 was ranked first here on a truncated reading of its dataset card. The full card reports the
>   publisher's matched training experiments, in which T91 trained clearly weaker nets than T80.
> - The audit measured **20.5% exact overlap** with the corpus, not "low".
> - **T91 is NO-GO** and has been removed from the ranking; every other source moved up one place. See
>   [§ T91 — NO-GO](#t91-filtered-binpacks--no-go-audited-2026-11-29) and
>   `experiments/GEN5-T91-PREACQUISITION-AUDIT.md`.

Baseline: 2,042,685,943 positions (65.4 GB), dominated by Lc0 T80 Jan–Mar 2024 (1.20B), fishnet 2025-01
(435.6M), Lichess analysis evaluations (289.8M), self-play (83.1M) and graded Gen 3 (33.5M).

Selection criteria, in order: existing engine evaluations (no relabelling), low overlap with the corpus,
tactical/positional/endgame diversity, clear licensing, reproducible download. Size is not the objective.

## Ranked shortlist

| # | Source | New positions (estimate) | Labels | Download / converted | Licence | Overlap risk |
|---|---|---|---|---|---|---|
| 1 | **Stockfish master-binpacks** (`official-stockfish/master-binpacks`), Stockfish-generated files only | **≈ 72B new distinct** available; a 1.2B tranche is the proposed pilot | Stockfish 5k-node (SF-generated files); Lc0-derived files are old T60–T80 data | 287.1 GB total / 32 B per position (1.2B = 38 GB) | ODbL-1.0 | **2.2–5.2%** measured for the SF files; **17–22%** for the Lc0-derived files |
| 2 | **PAWN Stockfish 100M** (`thomas-schweich/pawn-stockfish-100m`) | ~8–10B total; a 2B tranche | SF18 per-legal-move evals; tiers 0/1/128/256/1024 nodes | 2.73 TB total / ~64 GB per 2B | CC-BY-4.0 | **low** (SF18 self-play), opening overlap |
| 3 | **Stockfish 19 soft targets** (`avewright/stockfish-19-soft-targets`) | ~0.5–0.6M | **SF19, MultiPV-8, 100k nodes, soft** | 47 MB / ~19 MB | MIT | medium (Lichess ECO starts) |
| 4 | **Syzygy soft endgames** (`avewright/chess-soft-syzygy`) | ~0.5M | **perfect Syzygy WDL/DTZ**, soft top-8 | 9.7 MB / ~16 MB | MIT | low (endgames) |
| 5 | **Syzygy tablebases** (`jshriver/syzygy`) | 0 new positions; perfect labels for our endgames | tablebase WDL/DTZ | 73.8 GB | ODbL (uploader tag) | n/a |
| 6 | **vondele relabelled binpacks** (`vondele/master-binpacks_relabel`) | 0 new positions; **label upgrade** | relabelled with BT4-tf13tune | 270 GB | **none declared** | same positions as #1 |
| 7 | **Joeyfully IL 10M** (`Joeyfully/chess-stockfish-il-10m-d10-mpv5`) | ~8–10M | SF depth 10, MPV5, policy | 13.6 GB raw / 713 MB compressed | CC0-1.0 | medium (CC0 PGN exports) |
| 8 | **Lc0 eval-sampled** (`AkaMiru/lc0-eval-sampled`) | <1M | Lc0 root-move labels, teacher ~1500 Elo | 0.8 GB | CC-BY-4.0 | unknown |

**Rejected after audit:**

| Source | Decision | Why | Evidence |
|---|---|---|---|
| ~~Lc0 T91 filtered binpacks~~ (`adamtwiss/t91-binpacks-filtered`) | **NO-GO** | the publisher's matched tests: −64…−100 Elo vs filtered T80 at equal size; **20.5% exact corpus overlap**; draw-dominated labels | `experiments/GEN5-T91-PREACQUISITION-AUDIT.md` |

**Not shortlisted:** Lichess-derived evaluation sets (high overlap: `mateuszgrzyb/lichess-stockfish-normalized`,
`SaakethS/lichess-stockfish-canonical`, the standard-games dataset already assessed); `wraith1337/ruthless-lc0-feb-jun-2024`
(no licence, overlaps T80); `jshriver/t91-binpacks` and `Disservin/binpacks` (no licence); `xushawn/t91-binpacks-raw`
(expanded encoding, 5× larger for the same content); DFRC binpacks (variant chess, not standard).

## T91 filtered binpacks — NO-GO (audited 2026-11-29)

The full audit is `experiments/GEN5-T91-PREACQUISITION-AUDIT.md`; its evidence is in
`experiments/t91-audit/`. The audit is preserved as is; no further T91 data will be acquired.

* **Dataset-card training results.** These are the publisher's matched-control experiments (Coda engine,
  small SB100 nets), not reproduced by us. At matched trainable positions:
  - against an equal quantity of **filtered T80**: **−64.2 ± 16.2 Elo** (recipe A) and **−99.6 ± 21.0 Elo**
    (recipe B), both replicated;
  - against **the same T91 months unfiltered**: **−17.9 ± 9.1** and **−22.0 ± 10.0 Elo**;
  - on a separate T90 month, the same filter had helped (+28.6 ± 13.0 Elo).

  The card concludes: *"We would not recommend substituting this for known-good training data."*
* **Overlap — corrected.** Measured: **20.4–20.7% (≈ 20.5%)** of T91 trainable records already occur in
  the Gen 5 corpus. The comparison was against the T80 corpus regenerated exactly, plus self-play and graded g3;
  proxies were used for the rest. The overlap is 97% at fullmove 1–5, 55% at fullmove 6–10 and 45% beyond
  fullmove 100.
  - This replaces both the "low" rating above and the earlier head-sample figure of 10%.
  - New distinct positions are **≈ 2.3–2.4B** (estimate), not ~2.9–3.0B.
* **Labels.** On shared positions the raw scale is the same as T80's. Otherwise the labels differ:
  - 77–78% of games are drawn (T80: 54–55%);
  - 99% of near-level positions are drawn (T80: 73.5%);
  - decisive tails are thinner;
  - the filter overwrote the scores of marked positions, so they cannot be recovered.
* **What held up.** The counts (3.08B trainable, exact for March), the ODbL licence and compatibility with the
  converter.

## 1. Stockfish master-binpacks — largest existing-SF source

**Audited 2026-11-29:** `experiments/GEN5-MB-PREACQUISITION-AUDIT.md`. Verdict: **GO for a small pilot on the
Stockfish-generated files only** (`wrongIsRight_nodes5000pv2`, `data_pv-2_diff-100_nodes-5000`, a
`nodes5000pv2_UHO` slice; ≈ 1.2B positions, 38 GB), gated on an SF19 label check and an A/B. Do not ingest the
whole collection. Measured: 287.1 GB, ≈ 108.8B positions (≈ 81.6B after our filter), ≈ 72B new distinct;
exact corpus overlap 2.2–5.2% for the SF files and 17–22% for the Lc0-derived ones; the SF files contain no
opening positions and are 47–69% ≤ 12 pieces. `fishpack32` and `wrongNNUE_02_d9` are excluded on label
grounds; `dfrc_n5000` is a variant.

Confirmed: 13 binpacks, **372.8 GB**, ODbL. We already converted `fishpack32` (1.11B) and a 2.25B prefix
of `farseerT76`; those 3.36B positions are on HF (`mark43233/nexarch-binpacks`) but **not in the 2.04B
training set**.

Highest-value remaining files (sizes confirmed): `farseerT74` 20.1 GB, `farseerT75` 47.0 GB,
`nodes5000pv2_UHO` 40.3 GB, `data_pv-2_diff-100_nodes-5000` 31.6 GB,
`multinet_pv-2_diff-100_nodes-5000` 27.6 GB, `T60T70wIsRightFarseer` 33.0 GB, `training_data_pylon`
14.4 GB, `test80-2022-08` 10.8 GB, `wrongIsRight` 7.3 GB, `wrongNNUE` 5.8 GB, `farseerT76` remainder
~0.4B. Exclude `dfrc_n5000` (Fischer-random positions).

* **Position count:** the binpacks do not publish counts. Two known conversions bound the density:
  `fishpack32` 5.58 GB → 1.11B positions (199M/GB), `farseerT76` 6.14 GB → 2.67B (435M/GB, delta-encoded).
  At 200–435M/GB the full 372.8 GB is roughly **75–160B positions**; the ~200 GB of high-value slices is
  **40–87B**. This is an estimate, not a measurement.
* **Why it matters:** Stockfish's own training data at 5k nodes, from self-play and multinet sources, with
  low overlap with Lichess. It is the strongest existing-SF-eval source available. A 2–4B tranche
  (64–128 GB `.bin`) is the realistic first step, not the whole collection.
* **Caveats:** mixed generations and depths (farseer, 5k-node PV2, multinet, pylon); ODbL share-alike;
  some files are Lc0 test80 Aug 2022 (still low overlap with our T80). The existing converted sets are
  already available and should be counted before buying more storage.

## 2. PAWN Stockfish 100M — positional/policy diversity

Confirmed from the card: **100,000,000 self-play games** (five tiers of 20M), **2.73 TB**, CC-BY-4.0,
generated with a patched Stockfish 18, temperature 0.5, deterministic. Every position is annotated with
per-legal-move evaluations: `nnue_evals` (raw net) on every tier, `cp_evals` (search-ranked top-5) on the
search tiers; tiers are 0, 1, 128, 256 and 1024 nodes.

* **New positions:** ~8–10B if a game averages 80–100 plies (estimate). A 2B-position tranche from the
  1024-node tier is the sensible slice.
* **Labels:** shallow (1024 nodes max) and policy-oriented; the raw NNUE evals are from Stockfish 18, not
  19. Useful for **positional/policy distillation and diversity**, less so for high-quality value labels.
* **Storage:** 2.73 TB raw; ~64 GB `.bin` per 2B positions. CC-BY attribution required.

## 3. Stockfish 19 soft targets — small, highest label quality

Confirmed: 600,000 rows, 26 columns, MIT, 47 MB. SF19 (`edb0d9db`, `nn-1a298aa575a0.nnue`), full strength,
1 thread, 64 MB hash, **100,000 nodes, MultiPV 8**, soft targets, positions from Lichess ECO starts plus
0–4 random plies and SF19-vs-SF19 noise; deduped against its own run; a 5% split holdout.

* **Value:** the highest-quality labels in this list and exactly the SF19 target. 600k positions is 0.03%
  of the corpus, so it cannot move Gen 5 alone. It is an **anchor/validation set** and a source for
  soft-target distillation (our `.bin` stores one score; soft targets need a format/pipeline change).
* **Overlap:** positions start from Lichess ECO openings and may overlap fishnet/evals; medium risk, to be
  measured.

## 4. Syzygy endgames — perfect labels

* `avewright/chess-soft-syzygy`: **498,401 positions**, MIT, 9.7 MB, ≤5-piece endgames with perfect
  Syzygy WDL/DTZ, soft top-8 policy, `n_pieces` 3–5. Low overlap with the corpus (endgame positions), but
  small.
* `jshriver/syzygy`: **73.8 GB** of 3–6-piece tablebase files (ODbL per the uploader), 661 files. Not a
  position dataset; use it to label endgame positions sampled from our games or from the soft-syzygy set.
* **Value:** endgame accuracy is a measured weakness in the Stage 1 residual failures (11 of 15 residual
  1M-node failures were endgames). Perfect endgame labels are the cleanest fix for that specific gap.

## 5. Not recommended

* **vondele/master-binpacks_relabel** (270 GB): relabelled versions of the same master-binpacks positions
  with a newer net (BT4-tf13tune), but **no licence is declared** and there is no card. It is a label
  upgrade, not new positions. Revisit only if the licence is clarified.
* **Joeyfully IL 10M** (10M, depth 10, MPV5, CC0): shallow labels, medium overlap, policy-oriented. Low
  priority.
* **AkaMiru lc0-eval-sampled** (<1M, CC-BY): teacher ~1500 Elo; a bootstrap set, not a strength source.
* **Lichess-derived sets** (`mateuszgrzyb/lichess-stockfish-normalized`, `SaakethS/lichess-stockfish-canonical`,
  the standard-games dataset): high overlap with fishnet/evals; the standard-games pilot already measured
  15.5% unique-position overlap and a 20-day-per-billion labelling cost. Not a good marginal use.

## Proposed acquisition order

~~T91 filtered binpacks~~ — removed: NO-GO after its pre-acquisition audit (both gates failed; see above).

1. **master-binpacks slices** (start with `farseerT74` + `farseerT75` + `nodes5000pv2_UHO`, 107 GB
   binpack). Convert 2–4B positions (~64–128 GB `.bin`); audit overlap. Gate: label depth/consistency and
   overlap <10%. *A pre-acquisition audit with the T91 method comes first: full-file sampling, exact corpus
   overlap and label semantics.*
2. **PAWN 1024-node tier slice** (one tier ≈ 546 GB raw; sample 2B positions). Convert value labels;
   measure positional/phase diversity. Gate: labels not dominated by shallow-search noise.
3. **Soft-syzygy + Syzygy labels** (10 MB + 74 GB tablebases). Add 0.5M perfect endgame positions and
   re-label sampled endgames from our corpus. Gate: endgame loss improvement on the frozen unseen set.
4. **SF19 soft targets** (47 MB). Use as an anchor/validation set; soft-target training only if the
   pipeline is extended.

## Honest assessment

No dataset on this list makes Nexarch stronger than Stockfish 19 by itself. Stockfish 19's strength comes
from its search and its own NNUE, not from a public data file. The best marginal signals for Gen 5 are:

* **engine-strength diversity** — the farseer/5k-node Stockfish binpacks, which the corpus currently
  lacks, subject to their own audit;
* **perfect endgame labels** — Syzygy, aimed at the measured endgame weakness;
* **positional/policy diversity** — PAWN, at the cost of shallow labels and 2.73 TB.

Recency is **not** a signal in itself. The 2026 T91 Leela data trained weaker nets than 2024 T80 in its
publisher's matched tests, and it was rejected.

The corpus is already 2.04B positions from Lichess/fishnet/T80. Adding Stockfish self-play positions is
plausible only if they pass their audit. Adding more Lichess-derived data is not.

## Confirmed vs estimated

**Confirmed (from dataset cards/API):** T91 counts 4,439,231,466 / 3,079,586,543 trainable, 12.62 GB,
ODbL, MD5s; master-binpacks 13 files, 372.8 GB, ODbL, file sizes; PAWN 100M games, 2.73 TB, CC-BY-4.0,
five tiers, SF18, per-legal-move evals; SF19 soft targets 600,000 rows, 26 columns, MIT, SF19 100k nodes
MultiPV 8; soft-syzygy 498,401 rows, MIT, ≤5 pieces; syzygy 73.8 GB, 661 files; vondele 270.1 GB, no
licence; Joeyfully 10M, depth 10, CC0.

**Measured later (T91 audit, 2026-11-29):**
- T91 exact corpus overlap is 20.4–20.7%.
- New distinct positions are ≈ 2.3–2.4B (estimate).
- The converter reads T91 unchanged, but the T80 calibration is not validated for T91.
- The publisher's matched training results are negative (see the T91 section).

**Estimated:** master-binpacks position counts (200–435M/GB from two known conversions); PAWN positions
(8–10B at 80–100 plies/game); SF19 soft-target overlap (medium, unmeasured); conversion sizes at
32 B/position.

**Assumptions:** our trainer can use Leela Q-derived cp labels (it already does for T80); ODbL/CC-BY
attribution obligations will be recorded before any combined-dataset publication.
