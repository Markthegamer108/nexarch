# Data audit: Fishtest position acquisition (2026-11-26)

## Finding

The 200 `nexarch-fishtest-test-*-positions-json` Kaggle datasets uploaded on
2026-11-25/26 contain **no chess data**. Every file is the same 20,177-byte
Cloudflare browser-check page, saved under a `.zst` name:

```
$ file test_1000_positions.json.zst
HTML document, ASCII text, with very long lines (12494)
$ sha256sum test_1000_positions.json.zst
4f5039ad9286114c6f4a0aeff4985f0c3615a53735528fc663344607fcba12ec
$ grep -o '<title>[^<]*</title>' test_1000_positions.json.zst
<title>Checking your browser</title>
```

The page title is `Checking your browser`; the body says `Verifying you are not
a bot…`. It is the anti-bot interstitial served by `tests.stockfishchess.org`,
not a zstd archive.

## Scope

- 200 of 200 uploaded Fishtest datasets are affected.
- All 116 files whose SHA-256 was recorded during the Safeguard A read-back had
  the **same** hash and size (20,177 bytes), so the defect is uniform.
- The remaining 84 datasets were uploaded by the earlier, non-verifying script;
  a re-download of `nexarch-fishtest-test-1000-positions-json` produced the same
  20,177-byte hash, consistent with the same error page.

## Root cause

`kaggle/acquire-all-data.sh` ran
`nnue-pytorch/data/download_fishtest_data.py`, whose HTTP requests were answered
with the Cloudflare challenge page. The download helper accepted any file larger
than 10,000 bytes and did not inspect the payload. The upload helper then copied
the file to Kaggle and deleted the local copy. Safeguard A compared the uploaded
bytes with the local bytes correctly, but both sides were the error page, so the
integrity check passed.

## Impact

- No valid training data was lost. The 2.04B-position corpus
  (`graded-g3`, `t80-*`, `lichess-*`, `fishnet-*`, `selfplay-*`) is separate and
  untouched.
- 200 public datasets with no value exist under `markthegamer108`. They should be
  deleted or made private after review; deletion is destructive and is therefore
  left behind an explicit flag in `kaggle/cleanup-invalid-fishtest.sh`.
- `data/acquired/fishtest/nnue-pytorch` remains as a source checkout only. It is
  not training data.

## Corrective actions

1. `validate_download()` in `kaggle/lib.sh` now rejects HTML/Cloudflare pages,
   empty/too-small files, and archives with the wrong magic bytes. Both the
   acquisition and upload scripts call it.
2. `upload-all-to-kaggle.sh` refuses to upload a file that fails validation and
   never deletes it.
3. The dead sources `guyhawkins/fishtest-positions` and `lichess/lc0-t90` return
   404 on Hugging Face and have been removed from the acquisition plan.
4. Verified replacements, checked against the Hugging Face API on 2026-11-26:

   | Source | Licence | Contents |
   |---|---|---|
   | `official-stockfish/fishtest_pgns` | LGPL-3.0 | 28,414 Fishtest PGN/JSON files, updated 2026-11-21 |
   | `zhoudoe23/stockfish-fishtest-binpacks` | LGPL-3.0 | 21 monthly Fishtest binpacks |
   | `linrock/test80-2024` | see card | T80 binpacks, the source of the T80 corpus already in training |
   | `Lichess/chess-position-evaluations` | CC0-1.0 | 22 parquet shards |
   | `official-stockfish/master-binpacks` | ODbL-1.0 | Stockfish binpacks |

5. `data/acquired/master/uploaded_datasets.txt` was renamed to
   `invalid_fishtest_datasets.txt`; the valid-upload list is empty again.

## Status

Confirmed by direct file inspection and SHA-256. The replacement Fishtest
sources are verified to exist and their licence metadata is recorded, but no
replacement data has been downloaded or trained on yet.
