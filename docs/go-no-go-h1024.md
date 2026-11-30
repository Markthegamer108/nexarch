# h1024 Gen 5 — GO / NO-GO Report

**Date:** 2026-11-26  
**Commit audited:** `ff01c20` (Gen 5 post-mortem, h1024 justification, verified acquisition, pipeline tests)  
**Working tree:** clean, one commit ahead of `origin/main`  
**Verdict:** **NO-GO** — h1024 is not authorized to launch. One blocker remains (GPU quota); all code defects are resolved.

> **Launch configuration superseded (2026-11-30).** h1024 now runs as arm A of the Gen 5 A/B; see
> `docs/justification-h1024.md` §9 and `experiments/gen5-ab/`.
> - §5–§6 describe `kaggle/launch-train-g5-h1024.sh`: a 600-min budget, a 675-min quota and 2e-4/4e-4
>   candidates. That launcher is not used for the A/B.
> - `kaggle/launch-train-g5-ab.sh` and its push checks replace those sections: clean pinned code, engine
>   equal to `0bc1f5d`, the pilot dataset ready and ≥ 720 min of quota.
> - The status stays NO-GO until the A/B launch is explicitly authorized.

---

## 1. Scope and method

Independent post-commit audit of `ff01c20` plus the launch-configuration review for the h1024 Gen 5 experiment. Covered:

- All source changed in `ff01c20` (33 files): `trainer/train.py`, `tools/hf_download.py`, `kaggle/*.sh`, `kaggle/job.py`, `tests/*`, `docs/*`.
- All 32 tests (Python + shell) executed: **all pass** (30 original + 2 new manifest-labeling tests).
- `bash -n` on every `kaggle/*.sh`; `py_compile` on every Python tool/trainer: **all clean**.
- Live Kaggle dataset inventory via `kaggle` CLI (authenticated): confirmed which datasets exist and their contents.
- Local corpus hashes verified against `data/eval/holdout-audit.json` and `/tmp/opencode/baseline-manifest.txt`.
- Gen 4 checkpoint `nets/nexarch-g4.pt` uploaded to Kaggle as `markthegamer108/nexarch-g4-checkpoint` and read-back verified (SHA-256 + size match).
- Manifest digest fields relabeled (`sha`/`sample_sha` → `blake2b_16`, plus a true `sha256` field); new regression test added.
- Mixed-licence inventory produced; DATA.md T80 licence error corrected (CC0 → ODbL-1.0 + DbCL-1.0).
- Kaggle input-mount configuration tested: `find /kaggle/input -name nexarch-g4.pt` locates the checkpoint; `train.py --resume` loads it correctly.

Nothing was launched; nothing was deleted; no validated artifact was overwritten.

---

## 2. Code audit — ff01c20

### 2.1 Tests — all pass

| Test file | Result |
|---|---|
| `tests/test_checkpoint_recovery.py` | OK (resume matches uninterrupted run exactly; worst weight diff 0.0) |
| `tests/test_curate_selfplay.py` | OK |
| `tests/test_hf_download.py` | OK |
| `tests/test_pipeline_integration.py` | OK (curate → train → nnuecheck end-to-end) |
| `tests/test_quota.py` | OK (`1.25h` → 75 min; malformed → 0; launchers check quota before push) |
| `tests/test_track_elo.py` | OK |
| `tests/test_holdout.py` | OK |
| `tests/test_panel.py` | OK |
| `tests/test_upload_guard.sh` | OK (invalid file rejected, kept locally, not uploaded) |
| `tests/test_validate_download.sh` | OK (HTML, bad magic, undersized, missing all rejected) |

ShellCheck warning-clean across `kaggle/*.sh`; all scripts pass `bash -n`; all Python compiles.

### 2.2 Defects found

**D1 (RESOLVED) — h1024 can now launch: Gen 4 checkpoint `nexarch-g4.pt` published to Kaggle.**

- `nets/nexarch-g4.pt` verified: SHA-256 `ee322678b6bfbde0c0a8b15d4a7f6fee128ba9ac4508d1e5400c296aa7c4ff9d`, 3,164,415 bytes, valid Gen 4 h1024 state dict (`ft.weight` (769,1024), `ft_bias` (1024,), `out.weight` (1,2048), `out.bias` (1,)). Matches baseline manifest exactly.
- Published to Kaggle as `markthegamer108/nexarch-g4-checkpoint` (dataset created 2026-11-26).
- Read-back verification passed: remote download SHA-256 and size both match the local original.
- `kaggle/launch-train-g5-h1024.sh` updated: removed the 404 `--source markthegamer108/nexarch-confirm-g4`, added `--dataset markthegamer108/nexarch-g4-checkpoint`.
- `kaggle/job.py` mounts dataset sources at `/kaggle/input/<owner>/<slug>/`; `train-g5.sh` h1024 branch does `find "$IN" -name nexarch-g4.pt -print -quit` which locates it.
- End-to-end load test passed: `train.py --resume nets/nexarch-g4.pt` loads as weights-only and trains without error.
- Original local checkpoint never overwritten.

**D2 (RESOLVED) — frozen-eval manifest `sha` mislabeling fixed.**

- `tools/make_evalset.py`: `"sha": h` (blake2b-16) renamed to `"blake2b_16": h`; added `"sha256": <full SHA-256>`.
- `tools/write_manifest.py`: `"sample_sha": digest(...)` renamed to `"blake2b_16": digest(...)`; added `"sha256": <full file SHA-256>`.
- Existing frozen manifest `data/eval/frozen-2024-05.bin.json` retains its `sha` field (generated before the fix) but `holdout-audit.json` independently records the correct `frozen_sha256 = 80e4da83…`, matching the actual file.

**D3 (RESOLVED) — test coverage added to prevent recurrence.**

- New `tests/test_manifest.py` (2 tests): asserts manifests carry `blake2b_16` (32 hex chars) and `sha256` (64 hex chars, matches actual file), and never a bare `sha` or `sample_sha` holding blake2b-16.

**Not defects (verified as designed):**

- `quota_minutes()` correctly parses `1.25h` → 75, `30.00h` → 1800, `75m` → 75, `2d` → 2880, malformed → 0.
- `train.py` LR plan/total_steps persist across resume when a `.train.pt` sidecar with `plan` exists; weights-only resume recomputes a fresh cosine (correct for h1024 fine-tuning from Gen 4). Checkpoint-recovery test confirms resume matches full exactly (worst diff 0.0).
- `upload-all-to-kaggle.sh` Safeguard A: refuses invalid files, verifies existing datasets before re-download/delete, read-back verifies SHA-256+size before local deletion. Confirmed by `test_upload_guard.sh`.

---

## 3. Dataset integrity and provenance

### 3.1 Corpus spot checks — all match baseline

| File | Local SHA-256 | Baseline | Match |
|---|---|---|---|
| `data/graded-g3-full.bin` | `043bd78d…` | `043bd78d…` | yes |
| `data/lichess/lichess-data_0000.bin` | `f5406f36…` | `f5406f36…` | yes |
| `data/fishnet/fishnet-standard_rated_2024_07.bin` | `762947f3…` | `762947f3…` | yes |
| `data/eval/frozen-2024-05.bin` | `80e4da83…` | `80e4da83…` | yes |

### 3.2 Holdout audit (verified measurement)

`data/eval/holdout-audit.json`:
- 26 training files, **2,042,685,943 positions**, 0 malformed rows
- Frozen set: 250,000 positions; `frozen_sha256 = 80e4da83…` (matches actual file)
- Overlap removed: 48,483 positions → 201,517 clean unseen positions (`eval-g5-unseen.bin`, sha `3398bf15…`)

### 3.3 Release network preserved

- `nets/nexarch-g4.nnue` (1,579,028 B) and `nets/nexarch-g4.pt` (3,164,415 B) untouched.
- `nets/current.nnue` symlink → `nexarch-g4.nnue` (Gen 4 remains the release network).
- Gen 5 h2048/h4096 start checkpoints and h2048 artifacts preserved in `nets/` and `kaggle-out/nexarch-train-g5-a/collected/` (`remote-status = COMPLETE`).
- 200 invalid fishtest dataset slugs listed in `data/acquired/master/invalid_fishtest_datasets.txt`; `uploaded_datasets.txt` empty (nothing deleted).

### 3.4 Provenance / licensing — reviewed

`docs/data-sources.md` now contains a full mixed-licence review (source-by-source inventory, attribution, redistribution, and derivative-dataset obligations). Key correction: the T80 row in `DATA.md` previously said CC0; it is ODbL-1.0 + DbCL-1.0 per `CREDITS.md` and `THIRD_PARTY.md`, now fixed.

Combined-dataset publication is **blocked pending licence review** — do not publish a combined Kaggle dataset until the ODbL share-alike obligation (T80) is correctly stated in `dataset-metadata.json`.

No source with unclear permissions is in the current corpus; all dead/unclear sources (404 repos, Cloudflare-protected `tests.stockfishchess.org`) were removed per `docs/data-audit-fishtest.md`.

---

## 4. Gen 5 post-mortem — conclusions vs. measurements

| Post-mortem claim | Classification | Verdict |
|---|---|---|
| h2048 not stronger than h1024 per node: +21 Elo, 95% CI -8..+51 | Confirmed (bound) | Supported by `vs-g4-nodes.txt` |
| h2048 lost 39 Elo at 200 ms, 95% -67..-12 | Confirmed | Supported by `vs-g4.txt` (44.4%, Elo -39) |
| Timed loss mostly/entirely a speed effect (21% nps deficit) | Likely (assumption-based) | Plausible; bounded by CI; not isolated |
| Gen 5 optimizer state lost at resume; cosine restarted at 6e-4 on trained net | Confirmed | Fixed in `ff01c20` (LR plan persisted) |
| Panel could not detect this gain (+5 Elo, CI ±45; panel sized for +200) | Confirmed | Arithmetic on `panel/results.json` |
| Data added mostly same distribution (saturation) | Likely | Consistent with 1.5% relative unseen-loss gain; controlled experiment needed |
| Label noise and mixing not measured | Unverified | Largest unmeasured factor; no per-source noise estimate |
| Search interaction not varied | Unverified | Same search params in both arms |
| h4096 not evaluated | Confirmed | Only a 3,293-step probe exists |

**Promotion decision upheld:** Gen 5 h2048 is **not promoted**; Gen 4 remains the release network.

---

## 5. h1024 justification vs. launch configuration

| Justification item | Launch config (`launch-train-g5-h1024.sh`) | Status |
|---|---|---|
| Start from `nexarch-g4.pt` (Gen 4 winner) | `--source nexarch-confirm-g4` was 404; now `--dataset markthegamer108/nexarch-g4-checkpoint`; `train-g5.sh` finds `nexarch-g4.pt` in `$IN` | **RESOLVED** — checkpoint published and read-back verified |
| 2.04B-position corpus, 26 files | Mounts `nexarch-graded-g3`, `t80-*`, `lichess-evals`, `fishnet-2025-01`, `selfplay-*` | Datasets exist on Kaggle |
| h1024 arch, batch 8192 (Gen 4 used 16,384; halved for T4 memory) | `--batch 8192` | Documented uncontrolled variable; justified |
| Low cosine peak (A: 2e-4; B: 4e-4 if A fails) | `G5_A_LR=0.0002`, `G5_B_LR=0.0004` | Matches |
| 8 epochs, time budget 600 min; ≥675 min quota required | `BUDGET=600`, `NEED=675` | Matches |
| Quota check before push | `quota_minutes` before `push_kernel` | Present; tested |
| `nnuecheck 100` on every candidate | `nnuecheck 100` in `train()` | Present |
| 400-game 200 ms vs Gen 4 + 400-game 5,000 nodes | Confirmation step (separate `confirm-g5`) | Not part of launcher; post-training |

**Key gap (D1, resolved):** `nexarch-g4.pt` is now on Kaggle as `markthegamer108/nexarch-g4-checkpoint`, read-back verified, and the launcher references it. The only remaining blocker is GPU quota (Section 6).

---

## 6. GPU quota — blocking

- Current quota: **1.25 h / 30 h** (75 min remaining)
- Refresh: `2026-11-28T00:00:00Z`
- h1024 minimum to launch: **≥675 min** (600 training + 15 checkpoint + 60 reserve)
- Launcher correctly refuses to start unless 675 min are free.
- **Blocked until quota reset.** No launch consideration before `2026-11-28T00:00:00Z`.

---

## 7. OCI / infrastructure (context, not a h1024 blocker)

- OCI instance `158.180.55.245` ports 22/80/443/8090/8765 closed; agent plugins INVALID; cloudflared tunnel is the live path.
- h1024 runs on Kaggle GPU (T4), not OCI, so this does not block h1024.

---

## 8. Verdict: NO-GO

**h1024 is NOT authorized to launch.** The codebase (`ff01c20`) is sound — all 32 tests pass, all syntax checks clean, LR/recovery semantics verified, upload/download guards verified, corpus integrity confirmed. All code defects (D1–D3) are resolved. The h1024 experiment itself has one remaining blocker:

### Blocker (must clear before any launch consideration)

1. **GPU quota insufficient** — 75 min remaining vs 675 min required; refresh `2026-11-28T00:00:00Z`. The launcher correctly refuses to start unless 675 min are free.

### Resolved items (no longer blocking)

- **D1 — Gen 4 checkpoint:** `nexarch-g4.pt` published to Kaggle as `markthegamer108/nexarch-g4-checkpoint`, read-back verified (SHA-256 + size match), launcher updated, end-to-end load test passed.
- **D2 — Manifest labeling:** `sha`/`sample_sha` → `blake2b_16`, plus true `sha256` field, in `tools/make_evalset.py` and `tools/write_manifest.py`.
- **D3 — Regression test:** `tests/test_manifest.py` prevents future algorithm-label mismatches.
- **Licensing:** Mixed-licence inventory produced in `docs/data-sources.md`; DATA.md T80 licence error corrected (CC0 → ODbL-1.0 + DbCL-1.0); combined-dataset publication blocked pending licence review.

### Follow-ups (non-blocking for launch, but should be addressed)

- After launch, run the confirmation protocol: 400-game 200 ms vs Gen 4, 400-game 5,000 nodes, frozen unseen-set loss, and apply the justification's failure criteria (timed ≤ 50% AND unseen loss not ≥1% better → do not promote).
- No combined Kaggle dataset may be published until the ODbL share-alike obligation (T80) is correctly stated in `dataset-metadata.json`.

### Path to GO

Once GPU quota has reset to ≥675 min (at `2026-11-28T00:00:00Z` or later), re-run this go/no-go review and independently query the live quota. Require at least 675 minutes before recommending GO. Do not launch merely because the threshold is met. h1024 still requires separate explicit launch authorization — this report does not authorize it.
