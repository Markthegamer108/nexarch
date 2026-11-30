# G2 report — master-binpacks pilot deduplication

Date: 2026-11-29. **G2 complete; stopped before G3 (calibration).** No calibration was applied, no training
was run, and the existing corpus, weights, holdout sets, training configurations, h1024 and E2-TM are
untouched. Nothing is committed.

## Result

- **The approved split was achieved exactly: 60,000,000 wrongIsRight + 40,000,000 nodes5000 =
  100,000,000 unique new positions** (60.00% / 40.00%).
- **Mixture: 100,000,000 / 2,142,685,943 = 4.667%** (corpus 2,042,685,943 + pilot).
  - If the two small self-play sets that the h1024 launcher also attaches (1,795,166 positions) are counted,
    the share is 4.663%.
- No shortfall, no substitute ranges, no mixture change. Unique positions were left over and not selected:
  2,160,697 wrongIsRight and 20,341,369 nodes5000.
- **All 13 independent checks pass** (§6).

## 1. Corpus acquisition

- **The stuck download** was cancelled.
  - The partial file (1,153,433,600 bytes) was a sequential prefix of the archive. Its marker recorded the
    server's ETag `08cc9aa7…` and size 5,153,252,430.
  - The Kaggle CLI resumes only when ETag and size both match, using `Range` + `If-Range`, so a changed
    object would be re-downloaded whole.
  - **Verdict: safe to resume.** Resumed: 1.15 → 5.15 GB.
- **The Lichess archive** (4,198,363,605 bytes) needed three steps:
  1. The first attempt stalled at 3.44 GB and was stopped by the 600 s per-attempt limit.
  2. A transient DNS outage (`api.kaggle.com` unresolvable) then made the next 8 attempts fail
     immediately.
  3. After DNS returned, the download resumed under the same ETag check and finished in 18 s.
- **Correction: the Lichess download was unnecessary.**
  - All 20 Lichess shards were already local in `data/lichess/`. I had concluded only three were local
    from an earlier directory listing that was cut off.
  - The archive still served as an identity check: all 20 local shards are byte-identical (SHA-256) to the
    Kaggle members.
  - The fishnet archive was genuinely needed.
- **Integrity:**
  - Each archive's MD5 equals the server's ETag (`08cc9aa734f93dd02da69fb58bb2af03`,
    `45ce94763b2329e70e62bfb08aa86c37`).
  - Every member's CRC-32 was verified while it was read.
  - Member sizes equal the Kaggle listing, and record counts are exact: 435,613,130 fishnet and
    289,759,105 Lichess.
  - The archives were read in place and never extracted.
- **Sources processed locally:**
  - T80 Jan/Feb/Mar 2024 were regenerated with the corpus converter settings. The counts are exact:
    236,453,680 / 425,309,969 / 538,931,679.
  - The self-play, graded g3, AWS self-play and 11-24 self-play files are the same inodes as the files
    staged for their Kaggle uploads.
- **Disk:**
  - 33 GB free before acquisition.
  - Every download attempt required at least 15 GB free.
  - At least 16.4 GiB was free at every 5 s sample during the passes.
  - 18 GB is free now.

## 2. Deduplication method (as approved)

- **Canonical key.** The 24 placement bytes with unused piece nibbles forced to zero, plus side to move.
  - It is held as three 64-bit words and one byte. Equal words means the same position. No hash is
    involved.
  - Castling and en passant are excluded, as in the corpus audit.
  - Measured in every source: 0 records with non-zero padding, 0 records with more than 32 pieces, and side
    to move always 0 or 1.
- **128-bit index key** (two independent 64-bit mixes). It is used only to find candidates. Every hash
  match is confirmed by comparing the canonical words, so a collision can never merge two positions.
- **Exact pilot-side key set.** The 125,182,347 distinct pilot positions form one table. Every corpus record
  is streamed once against it. There is no Bloom filter and no false positives.
- **Bounded processing.**
  - Input is read in 4M-record chunks.
  - The pilot was split into 256 buckets of 517,601–522,356 entries each.
  - Corpus passes ran in parallel against one shared, memory-mapped table.
- **Unit tests before the full run:**
  - Injecting 1,000 within-source duplicates and 500 cross-source copies changed the measured counts by
    exactly +1,000 and +500.
  - Feeding a source's own records back as the "corpus" hit exactly its group count, via both a file and a
    ZIP.

## 3. Exact counts

| stage | wrongIsRight | nodes5000 | total |
|---|---:|---:|---:|
| acquired after our filter (records) | 68,850,859 | 64,208,208 | 133,059,067 |
| within-source duplicates removed | 4,731,451 | 879,988 | 5,611,439 |
| nodes5000 records whose position is also in wrongIsRight (attributed to wrongIsRight) | — | 2,265,281 | 2,265,281 |
| **distinct positions** | **64,119,408** | **61,062,939** | **125,182,347** |
| in the 2.04B corpus | 1,953,042 | 719,361 | 2,672,403 |
| only in the two h1024 extra self-play sets | 5,669 | 2,209 | 7,878 |
| UHO 8-move match-book positions | 0 | 0 | 0 |
| **unique new** | **62,160,697** | **60,341,369** | **122,502,066** |
| **selected (hash priority)** | **60,000,000** | **40,000,000** | **100,000,000** |

Notes on the counts:
- 1,218,517 distinct positions occur in both sources; all of them are attributed to wrongIsRight.
- The grouping by 128-bit key and the recount by canonical words alone both give 125,182,347 groups:
  **0 key collisions**.
- **Within-source duplication was higher than the audit's sparse samples suggested.** wrongIsRight repeats
  6.9% of its records: 2,514,249 positions occur more than once, up to 147 times. G2 handles this exactly.

## 4. Split before and after deduplication

| stage | wrongIsRight | nodes5000 |
|---|---:|---:|
| acquired records | 51.74% | 48.26% |
| distinct positions | 51.22% | 48.78% |
| unique new (after corpus and book removal) | 50.74% | 49.26% |
| **final selection** | **60.00%** | **40.00%** |

The 60/40 split is set by the pre-registered hash-priority trim. Both sources had more unique positions than
their share.

## 5. Corpus overlap by source

| corpus source | records streamed | pilot positions found | sample hits (key / hash-free) |
|---|---:|---:|---:|
| T80 2024-01 | 236,453,680 | 588,756 | 2,293 / 2,293 |
| T80 2024-02 | 425,309,969 | 865,078 | 3,128 / 3,128 |
| T80 2024-03 | 538,931,679 | 1,003,044 | 3,489 / 3,489 |
| self-play 2026-11-22 | 83,101,759 | 445,281 | 2,401 / 2,401 |
| graded g3 | 33,516,621 | 209,519 | 1,214 / 1,214 |
| fishnet 2025-01 | 435,613,130 | 351,090 | 1,966 / 1,966 |
| Lichess evaluations | 289,759,105 | 921,439 | 4,398 / 4,398 |
| self-play AWS 2026-11-23 (h1024 extra) | 1,189,526 | 14,765 | 162 / 162 |
| self-play 2026-11-24 (h1024 extra) | 605,640 | 12,681 | 130 / 130 |

The sources overlap each other, so the union is 2,672,403 positions in the corpus plus 7,878 found only in
the extras. **No record in any source had a matching key but different canonical words.**

**Comparison with the audit.**

| | wrongIsRight | nodes5000 |
|---|---:|---:|
| audit, sample-based share of records | 4.7% | 2.2% |
| G2, exact share of records | 5.88% | 3.08% |
| G2, exact share of distinct positions | 3.05% | 1.18% |

Repeated positions are more often corpus positions, which is why the share of distinct positions is lower
than the share of records.

## 6. Independent verification (`g2_verify.py`, no 128-bit key used)

| check | result |
|---|---|
| output record counts exactly 60,000,000 and 40,000,000 | PASS |
| every output record byte-identical to its raw source record; indices strictly increasing | PASS (0 mismatches) |
| 100M outputs pairwise distinct; no position in both files | PASS (0 / 0) |
| no nodes5000 output position occurs anywhere in the 68.85M wrongIsRight records | PASS (0) |
| no UHO 8-move book position in the outputs | PASS (0) |
| key method and hash-free method agree per sample record, for all nine corpus sources | PASS (200,000 records; 9,194 in-corpus by each; 0 disagreements) |
| no selected sample record is in the corpus (hash-free method) | PASS (0 of 156,412) |
| local Lichess shards equal to the Kaggle archive members | PASS (20/20) |
| archive MD5 equals the server ETag | fishnet ✔, Lichess ✔ |

The hash-free checks partition positions by their canonical words (16 partitions of 1.56M–12.70M) and compare
the full words within each partition.

## 7. Resource usage (measured)

| step | wall time | records | throughput | peak private memory | peak RSS incl. mapped files |
|---|---:|---:|---:|---:|---:|
| pilot build (bucket + group + table) | 3 min 58 s | 133,059,067 | 597k/s | 881 MiB | 9,397 MiB |
| corpus phase A: T80 ×3, self-play, g3, extras (4 parallel) | 11 min 21 s | 1,319,108,874 | 0.49–1.46 M/s per process | ≤ 587 MiB per process | ≤ 5,502 MiB per process (shared table) |
| corpus fishnet (ZIP) | 3 min 34 s | 435,613,130 | 2.03 M/s | 664 MiB | 5,622 MiB |
| corpus Lichess (ZIP, alongside fishnet) | 2 min 29 s | 289,759,105 | 1.95 M/s | 665 MiB | 5,628 MiB |
| selection and output | 1 min 18 s | 100,000,000 written | — | 1,677 MiB | 4,097 MiB |
| independent verification | 5 min 7 s | — | — | 2,283 MiB | 9,039 MiB |

How to read the memory columns:
- "Peak RSS" counts the file-backed pages of the memory-mapped inputs and the 125M-row table. Those pages
  are reclaimable and shared between processes.
- "Peak private memory" is the sampled anonymous RSS.
- System available memory never fell below **8.06 GiB** during the passes.

Other costs:
- **Downloads:** 512 MiB of G1 ranges + 32 MiB top-up, then 4.0 GB to finish fishnet and 4.2 GB of Lichess
  (the Lichess download was unnecessary, §1).
- **Compute:** about 25 minutes in total, excluding download time (the Lichess pass overlapped fishnet).
- **Disk now used under `~/.cache/nexarch-mb-pilot`:** corpus archives 8.8 GB, G2 work 14 GB (including
  buckets 2.7 GB and table 6.3 GB), raw pilot 4.0 GB, G1 ranges 1.1 GB, tests 0.5 GB. 18 GB free.

## 8. Artifacts

| file | records | SHA-256 |
|---|---:|---|
| `~/.cache/nexarch-mb-pilot/g2/final/pilot-wrongIsRight-60M.bin` | 60,000,000 | `61defe7255745440f93b0eb3dc8770aabfe8075e4411d04f8023e19869c6818b` |
| `~/.cache/nexarch-mb-pilot/g2/final/pilot-nodes5000-40M.bin` | 40,000,000 | `198feea8f59019ca70a62fe0378e9c493fb3e544109f7d4350dae0858f7143d6` |
| `selected-idx-wrongIsRight_nodes5000pv2.npy` | 60,000,000 | `e7b37a67ceacbe7ba9e5bb5bc3c7102357b33c9451714c24730f48239189a860` |
| `selected-idx-nodes5000pv2_UHO.npy` | 40,000,000 | `fb797e1ff6e0ff225936d7970b0da2a1d99f2847ee507788bac40aca14f0d304` |

- The outputs are raw converter records in raw-file order. **The scores are not calibrated**; that is G3.
- The input raw files (SHA-256 prefixes `e158d3a2…`, `e68cf5a1…`) and the group-table hashes are in
  `g2/build.json`.
- Manifests and logs are in `experiments/mb-pilot/g2/`: `build.json`, `select.json`, `verify.json`, nine
  corpus-pass summaries, converter logs, memory/disk logs, `fetch.log`, inode identity and the unit-test
  results.

## 9. Caveats and corrections

- **The key ignores castling rights and en passant.** This is consistent with the corpus audit:
  positions that differ only in those are treated as the same.
- **Two extra dedup references.** The two h1024-attached self-play sets were used as references and
  removed 7,878 positions. They are not part of the 2.04B corpus definition, so this is the conservative
  choice.
- **An error in the T91 and master-binpacks audit reports.** Both say the Lichess corpus was not local and
  used three shards as a proxy; in fact all 20 were local. Their conclusions are unaffected, because the
  proxies added at most 1 pp and G2 has now measured Lichess exactly. The reports have not been edited.
- **Superseded script.** `g2_keys.py`, an earlier draft that never produced output, was removed; it is
  superseded by `g2_build.py`.

## 10. Next

**G3 (apply the per-file calibrations, post-rescale distribution check, 1,000-position SF19 spot check) is
waiting for approval.** No training before every gate has evidence.
