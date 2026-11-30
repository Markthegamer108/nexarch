# G4 report: fixed mixture manifest for the master-binpacks pilot

Date: 2026-11-29. **G4 complete; stopped for independent review.** Scope:
- **Done:** the manifest was created and verified. Both shards were only read: nothing was resampled,
  reordered, regenerated, relabelled or recalibrated.
- **Not done:** no training was run or launched, no cleanup, nothing committed.
- **Untouched:** checkpoints, networks, holdout sets, training configurations, h1024, E2-TM, and the
  calibration and selection decisions.

**G4 approval is not training approval.**

## Result

| requirement | result |
|---|---|
| pin 60,000,000 wrongIsRight + 40,000,000 nodes5000 = 100,000,000 calibrated positions | **PASS**: declared and actual |
| reference the verified G3 outputs | **PASS**: `pilot-wrongIsRight-60M.calibrated.bin`, `pilot-nodes5000-40M.calibrated.bin` |
| full SHA-256, exact counts, source provenance, calibration identifiers, G2/G3 references | **PASS**: 193 hash-pinned references (186 distinct files) |
| 60/40 preserved, outputs unmodified | **PASS**: fractions exactly 3/5 and 2/5; shard hashes identical before and after G4 and equal to the G3 records |
| both hashes match | **PASS** |
| both record counts match | **PASS**: by file size (no remainder) and by memmap |
| combined count exactly 100,000,000 | **PASS** |
| proportions exactly 60/40 | **PASS**: exact rational arithmetic, from both the declared and the actual counts |
| all referenced provenance artifacts exist and match their recorded hashes | **PASS**: 186/186 files exist with equal size and SHA-256; 187/187 earlier records agree |

Verification result: **25/25 checks pass** (`g4/verify.json`). The verifier exits 0.

## The manifest

`experiments/mb-pilot/g4/pilot-mixture-manifest.json`
- sha256 `0fb64bda4a0d51ef1bbbda4ff120d3d008aa7a96e8cf575f9c95bb25e19c42cf`, 90,508 bytes, mode 444.
- **mixture_id** `a7123c41b68fbcf05a5bd0fb51a3f3e43be693917cd490e1662ae6c285af5594`. This is the SHA-256 of
  one line per shard (`<source> <records> <sha256>`), so it identifies the mixture independently of the JSON
  formatting.

| shard | path | records | bytes | share | sha256 |
|---|---|---:|---:|---:|---|
| wrongIsRight_nodes5000pv2 | `~/.cache/nexarch-mb-pilot/g3/pilot-wrongIsRight-60M.calibrated.bin` | 60,000,000 | 1,920,000,000 | 3/5 | `6533e38d5b32146369fa6bacecd12751b3381851512add3dab4ec6621bf69481` |
| nodes5000pv2_UHO | `~/.cache/nexarch-mb-pilot/g3/pilot-nodes5000-40M.calibrated.bin` | 40,000,000 | 1,280,000,000 | 2/5 | `ff657cd54678c1c55558562d702bdcbbfc5324ab75d7a11f2aa180193e1d030a` |
| **total** | | **100,000,000** | **3,200,000,000** | | |

What the manifest records:
- **Mixture.**
  - Both shards are used as stored (G2 raw-file order), with no resampling, reordering or weighting.
  - Each position is used at most once per epoch, with no repetition and no upweighting (plan §6).
  - Dose context: corpus 2,042,685,943 + pilot = 2,142,685,943, a pilot share of 100,000,000/2,142,685,943
    = 4.667%.
- **Record format.** The 32-byte layout. Scores are calibrated cp from White's view; results are from White's
  view.
- **Calibration identifiers, per shard:**
  - the table: `b5b9ba04…` (wrongIsRight) or `9b8707e7…` (nodes5000);
  - its 10,000-position fit sample, and the audit sample that sample was drawn from;
  - the SF19 engine (`0f83d24c…`) and grader config;
  - the rescale command, and the `.rescaled` marker with its text;
  - the calibrated range and the G3 application checks.
- **Source provenance, per shard:**
  - dataset `official-stockfish/master-binpacks`, revision `1e095a75…`, file, size, and whole-file SHA-256
    (the LFS oid);
  - every byte range (18 for wrongIsRight, 16 for nodes5000), with its offset, content-range, chunk count,
    positions read and kept, and the SHA-256 of the downloaded part;
  - the range file;
  - the converter: source at `e668d44`, binary `e429f81b…`, filter;
  - the conversion output, `e158d3a2…` / `e68cf5a1…`;
  - the counts at every step, and the ODbL licence note.
- **Lineage.**
  - Per shard:
    - the G2 raw-score output (`61defe72…` / `198feea8…`);
    - the selected indices and dedup rows;
    - the paired raw and calibrated scores.
  - Shared:
    - the dedup index (10 table files and meta);
    - the corpus-hit bitmaps of all 9 reference sources;
    - the UHO 8-move book, at its git HEAD blob.
- **Tools.** `rescale_scores.py`, `grade.py`, `relabel_ensemble.py`, `binpack2nexarch.cpp` and `build.sh`, with
  their SHA-256 and git HEAD blobs.
- **G2/G3 references.**
  - G2 `verify.json`: all checks pass.
  - G2 `select.json`: no shortfall.
  - G3 `g3-calibration.json`, `g3-anomalies.json` and `pilot-manifest.json` (all re-hash checks pass).
  - The G3 spot-check gate: MAE 45.5 cp, pass.
  - 106 evidence files: every G1–G3 file in `experiments/mb-pilot/` and every file in
    `experiments/mb-calibration/`.
- **Unpinned documents.** The plan, the source audit and the source ranking are living documents, so they are
  referenced by path only.

Earlier records:
- **Cross-checked.** Every hash that an earlier gate recorded was recomputed and checked against that record,
  which is named in `recorded_in`. The builder aborts on any mismatch.
- **Recorded for the first time in G4** (16; marked `first_recorded: "G4"`; no earlier hash existed):
  - the two `.rescaled` markers;
  - the two `selected-rows` files;
  - the dedup-index `meta.json`;
  - the 9 corpus-hit bitmaps;
  - the UHO book;
  - `experiments/mb-calibration/sha256sums.txt`.

## Verification (`g4_verify.py`, independent of the builder)

The verifier reads only the manifest and the files it names. It has its own record layout, padding mask,
hashing and git-blob code, and imports nothing from the builder or the G2/G3 scripts.

| group | checks | result |
|---|---|---|
| declared mixture | the two required shards and names; 60M/40M; total 100M; fractions 3/5 and 2/5; bytes = 32 × records; mixture_id recomputes; manifest read-only | PASS |
| actual shards | SHA-256; record count from size and memmap; actual total 100M; actual fractions exactly 60/40 | PASS |
| references | 193 objects / 186 files / 20.4 GB hashed: exist, sizes, SHA-256; 187 earlier records; git blobs; marker texts; unpinned documents exist | PASS |
| content lineage, all 100M records | bytes 0–23 and 26–31 equal the G2 output; every calibrated score equals the pinned calibration applied to the G2 raw score; paired-score file equals both; G2 output = conversion[selected_idx], indices strictly increasing | PASS (0 mismatches) |
| record validity, all 100M records | side to move 0/1; result 0/1/2; 2–32 pieces; unused nibbles zero; scores within the calibrated range | PASS (0 violations) |
| distinctness | all 100,000,000 canonical positions sorted and compared exactly (no hashing) | PASS (0 duplicates; 0 across shards) |

Shard integrity:
- **Hashes unchanged.** The shard hashes from an independent `sha256sum` are identical before and after G4,
  and equal to the G3 records.
- **Files untouched.** Inode and mode are unchanged. The mtimes are still G3's (20:35:48 and 20:36:21).

**Negative control** (`g4/negative-control/`; a deliberately broken copy, never to be used):
- **Defects introduced:**
  - one shard hash altered;
  - one evidence hash altered;
  - the split changed to 59,999,999/40,000,001 with the total kept at 100M;
  - one lineage path pointed at a missing file.
- **Result:**
  - The verifier failed exactly the 13 checks these defects touch and exited 1.
  - It passed the 12 unaffected checks, e.g. the actual files still total 100M at exactly 60/40.
- **Immutability:**
  - Re-running the builder on the existing manifest is refused (exit 1); the manifest's hash is unchanged.
  - The manifest is not writable.

**Cost:**
- **Builder:** 22 s.
- **Verifier:** 98.5 s, of which the exact distinctness sort took 46 s.
- **Memory:** peak RSS 8.6 GiB, including memory-mapped file pages; at least 9.8 GiB was available.
- **Other:** no GPU; 15 GB disk free.

## Notes for the reviewer

- **The corpus side is not pinned.** The manifest defines the corpus (arm A, and arm B's other 2.04B) by count
  only. Pinning the corpus files, e.g. the Kaggle dataset versions and hashes the arms would load, would be a
  separate step.
- **The pinned shards live in the cache.** They are under `~/.cache/nexarch-mb-pilot/g3/`, as are the lineage
  intermediates.
  - Any later cleanup must keep the two shards.
  - Removing intermediates would make their lineage references stop verifying. The shards and the repository
    evidence would still verify.
- **What read-only protects.** Mode 444 guards against accidental writes; the hashes are what make the
  manifest immutable. The shards keep mode 644 (unchanged): making them read-only would change the outputs'
  metadata, so it was not done. It is available on request.
- **The evidence cross-check source.** The 106 evidence files were checked against
  `experiments/mb-pilot/sha256sums.txt` as written at the close of G3. Refreshing it for G4 adds the G4 files
  and keeps the existing values.

## Artifacts (`experiments/mb-pilot/`)

| file | sha256 |
|---|---|
| `g4/pilot-mixture-manifest.json` (the manifest, read-only) | `0fb64bda4a0d51ef1bbbda4ff120d3d008aa7a96e8cf575f9c95bb25e19c42cf` |
| `g4/verify.json` (25/25 pass) | `049daa4bd21076967558068999984b9783748ea196d83d858458571e39944b4e` |
| `g4/verify.out` | `4e1fa8bb538d3c2c56816074289742b6298f5e32cf8dad470f773c9f466c0f71` |
| `g4/manifest.out` | `e415f21692bcf78a8068061611d9a447edb87eeebbb3e6cc7463cec7f95cd09b` |
| `g4/negative-control/tampered-manifest.json` (broken on purpose) | `b6bc799a828d44df1645ac74c8f9067b88e360a7f776503cce21ae4cce348eb6` |
| `g4/negative-control/tampered-verify.json` (13/25 fail) | `e3a619ba5d41e505eaebf3dd27ca043bf9d2af0b47c8ddb50df32842c5f234cf` |
| `g4/negative-control/tampered-verify.out` | `91e565db2e825238e86f342bc43f4414dd774cc1a2cc7e6324a93828ac116df9` |
| `g4_manifest.py` (builder; its hash is recorded in the manifest) | `1e381673c5ff48b1ad611998bdc44069692ff6903ba361d02a64a6bd8b73cff9` |
| `g4_verify.py` (verifier) | `a33cedf31d84fddbd04429f3b983b1aa370706ce88af87f3078cbf5fbfc6301a` |

To re-verify:

```bash
.venv/bin/python -I experiments/mb-pilot/g4_verify.py . experiments/mb-pilot/g4/pilot-mixture-manifest.json /tmp/verify.json
```

It exits 0 only if all 25 checks pass.

## Next

Stopped. G5, the A/B training, needs its own explicit approval. Plan §8 schedules it after the h1024 decision,
and nothing has been launched.
