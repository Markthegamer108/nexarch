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

## Mixed-licence review — training corpus

The training corpus combines sources under different licences. Before any
combined dataset is published (uploaded to Kaggle or redistributed), the
implications below must be reviewed. **No combined dataset is published yet.**

| Source | Positions | Licence | Attribution | Redistribution | Derivative-dataset obligation |
|---|---|---:|---|---|---|
| Lichess fishnet-evals 2025-01 | 435,613,130 | CC0-1.0 | credit Lichess | free | none (public domain) |
| Lichess evaluation database | 292,096,635 | CC0-1.0 | credit Lichess | free | none (public domain) |
| Lc0 T80 2024 Jan/Feb/Mar | 1,200,695,328 | ODbL-1.0 + DbCL-1.0 | credit Leela Chess Zero project | free, but share-alike | derivative databases must remain ODbL |
| Gen 3 graded core | 33,516,621 | MIT (ours) | credit Mark Ivanovskyy | free | none beyond MIT notice |
| Gen 3/4 self-play | 83,101,759 | MIT (ours) | credit Mark Ivanovskyy | free | none beyond MIT notice |
| AWS self-play 2026-11-23 | 1,189,526 | MIT (ours) | credit Mark Ivanovskyy | free | none beyond MIT notice |

**Obligations summary:**

- **CC0-1.0 sources** (Lichess fishnet, Lichess evaluations): public domain. No attribution legally required, but crediting Lichess is good practice. No restriction on redistribution or derivatives.
- **ODbL-1.0 + DbCL-1.0** (Lc0 T80): the database and its contents are under ODbL/DbCL. You may redistribute, but any derivative database (including a converted/training subset) must be shared under the same ODbL licence, with the dataset kept open. Converting T80 binpacks to Nexarch format does not change the licence — converted files keep ODbL-1.0 + DbCL-1.0 (see `THIRD_PARTY.md` and `CREDITS.md`).
- **MIT (own)**: Nexarch self-play, graded core, and AWS self-play are MIT licensed. Attribution via the MIT copyright notice is required on redistribution.

**Incompatibility note:** Combining ODbL-1.0 (T80) with CC0-1.0 (Lichess) in one published dataset means the combined dataset inherits ODbL's share-alike obligation. This is permitted but must be clearly labelled. Do not publish a combined Kaggle dataset until this has been reviewed and the licence is correctly stated in `dataset-metadata.json`.

**Not in corpus (audited, blocked or deferred):**
- `official-stockfish/master-binpacks` (ODbL-1.0): not in the corpus. **Audited 2026-11-29**
  (`experiments/GEN5-MB-PREACQUISITION-AUDIT.md`): 287.1 GB; **≈ 108.8B total positions**, **≈ 81.6B after
  our filter**, **≈ 72.5B new distinct** (all estimates from sampled bytes/position, not exact totals). Not
  blocked by a licence term: the ODbL share-alike and attribution obligations are the same as for T80. A
  bounded 100M-position pilot on two Stockfish-generated files was approved and built (`experiments/mb-pilot/`,
  G1–G4). It is arm B's input in the Gen 5 A/B, which has not run. Its private Kaggle dataset,
  `nexarch-mb-pilot-100m`, is staged but not uploaded; it would carry only master-binpacks data, with ODbL-1.0
  metadata and a LICENSE notice (`experiments/gen5-ab/UPLOAD-CHECKLIST.md`). SF19 calibration is in
  `experiments/mb-calibration/`.
- `fishpack32.bin` (ODbL-1.0, 35,576,086,528 bytes): not yet in the corpus; deferred pending duplication audit and licence review.
- Community sets on Hugging Face (mateuszgrzyb CC-BY-4.0, AGundawar Apache-2.0, etc.): not acquired; unclear or non-commercial terms may apply.

**DATA.md correction:** The T80 row previously said CC0; it is ODbL-1.0 + DbCL-1.0 per `CREDITS.md` and `THIRD_PARTY.md`. Fixed 2026-11-26.
