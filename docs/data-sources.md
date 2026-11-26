# Data sources

Every source below was checked against its API or HTTP endpoint on 2026-11-26.
A source is listed as **verified** only when the repository or URL exists and
its licence is stated. Existence is not a quality claim, and no source here is
approved for training until its positions have been audited against the current
corpus.

## Verified

| Source | Licence | Contents | Access |
|---|---|---|---|
| `Lichess/fishnet-evals` | CC0-1.0 | Stockfish evals, one parquet per month | Hugging Face dataset API |
| `official-stockfish/fishtest_pgns` | LGPL-3.0 | 28,414 Fishtest PGN/JSON files, updated 2026-11-21 | Hugging Face dataset API |
| `zhoudoe23/stockfish-fishtest-binpacks` | LGPL-3.0 | 21 monthly Fishtest binpacks | Hugging Face dataset API |
| `linrock/test80-2024` | see dataset card | T80 binpacks, the source of the T80 corpus | Hugging Face dataset API |
| `Lichess/chess-position-evaluations` | CC0-1.0 | 22 evaluation parquet shards | Hugging Face dataset API |
| `official-stockfish/master-binpacks` | ODbL-1.0 | Stockfish binpacks | Hugging Face dataset API |
| `https://database.lichess.org/standard/` | CC0-1.0 | Lichess games, monthly PGN.zst | direct HTTP |

`mark43233/nexarch-binpacks` is our own ODbL-licensed conversion. The full
`fishpack32.bin` file is 35,576,086,528 bytes (1,111,752,704 positions) with
SHA-256 `e7eed1a3295725b17e91ea6311f5687c588395f3b72f0f535c78abc5ea2ecdca`.
An earlier note recorded a 15 GB prefix and a different hash; that was wrong.

The old `kaggle/acquire-all-data.sh` used to print "verified working sources"
while pointing at several repositories that do not exist. It has been replaced
by an explicit wrapper around `tools/hf_download.py`; it refuses to start with no
source selected.

## Dead or unverified

Checked on 2026-11-26 and currently unusable:

| Claimed source | Result |
|---|---|
| `guyhawkins/fishtest-positions` | 404, repository not found |
| `lichess/lc0-t90` | 404, repository not found |
| `lichess/lc0-training` | 404, repository not found |
| `https://www.computerchess.org.uk/ccrl/4040/pgn/CCRL-4040.pgn.zst` | 404 |
| `https://tcec-chess.com/archive/season27.pgn` | 404 |
| `https://github.com/official-stockfish/nnue/releases/download/nnue-19/nn-19.bin` | 404 |
| `https://storage.lczero.org/files/networks-contrib/bestnets/` | 404 for directory listing; exact file URLs not verified |

`tests.stockfishchess.org` is protected by a Cloudflare browser check. A scripted
download without a browser gets a 20,177-byte HTML page. This is how 200 invalid
Kaggle datasets were created; see `docs/data-audit-fishtest.md`.

## Acquisition protocol

1. Name the exact repository, revision, file, licence, and expected size.
2. Download to a `.part` file with resumable HTTP and bounded retries.
3. Reject HTML, empty, and too-small files; verify archive magic bytes.
4. Verify SHA-256 when the source publishes one, then write a manifest with
   repository, revision, licence, path, size, and digest.
5. Upload only through `kaggle/upload-all-to-kaggle.sh`, which downloads the
   remote copy again and compares size and SHA-256 before any local deletion.
6. Never mix sources with incompatible licences in one dataset. The MIT engine
   and the third-party data licences are listed in `THIRD_PARTY.md` and
   `CREDITS.md`.

## Already in the training corpus

These are on Kaggle and do not need to be acquired again:

- Lichess fishnet-evals 2025-01: 435,613,130 positions.
- Lichess evaluation database: 292,096,635 positions.
- Lc0 T80 2024 Jan/Feb/Mar: 1,200,695,328 positions.
- Gen 3 graded core: 33,516,621 positions.
- Gen 3/4 self-play: 83,101,759 positions.

Acquiring more of the same distribution before the h1024 data-quality
experiment would confound it. The next acquisition should be justified by the
label-noise or duplication study, not by volume alone.
