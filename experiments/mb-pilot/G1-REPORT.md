# G1 report — master-binpacks pilot acquisition

Date: 2026-11-29. **G1 only.** The 32 approved 16 MiB ranges were acquired and verified. No pilot
conversion, deduplication or training was run. Nothing is committed.

## 1. Source integrity

| | wrongIsRight | nodes5000 |
|---|---|---|
| file | `wrongIsRight_nodes5000pv2.binpack` | `nodes5000pv2_UHO.binpack` |
| revision | `1e095a758c630bc58d0b6dac4da44fcd38ac89c2` | same |
| size | 7,319,926,088 B | 40,292,454,358 B |
| LFS sha256 | `54cbbfaf…a9e8e` | `7a80e6d2…dc34` |
| ranges acquired | 16 | 16 |
| `x-linked-etag` matches LFS sha256 | 16/16 | 16/16 |
| `x-linked-size` matches | 16/16 | 16/16 |
| `content-range` / `content-length` correct | 16/16 | 16/16 |

The HF metadata chain is verified: `x-linked-etag` is the published LFS sha256, `x-linked-size` is the
published size, and every `content-range` is `bytes offset-(offset+16 MiB-1)/size`. A range download cannot
recompute the whole-file sha256; the byte-level safe method is designed in the plan §2b (stream the full
file through SHA-256 while copying the ranges, 47.6 GB download). It was not executed because G1 is limited
to the 512 MiB range acquisition.

## 2. Range verification

- **Local boundary test** (`range-integrity.json`): 16 MiB windows at offsets 0, 1, 12,345, 1,000,000,
  size/2 and size−16 MiB of the T91 March binpack each yielded 15–16 complete chunks; the extracted bytes
  were identical to the original at the same offsets; all converted with 32-byte alignment. A 64 KiB window
  yielded no complete chunk and was rejected, as designed.
- **HTTP dry run** before G1: one 16 MiB range at offset 1,000,000 from each pilot file; 15 chunks each;
  conversion aligned; headers matched.
- **G1 ranges**: all 32 ranges parsed to complete chunks (15–16 per range; 246 chunks wrongIsRight, 240
  nodes5000); every range converted independently with 32-byte alignment; no parse or conversion errors.
- **Boundary handling**: the extractor skips the partial first chunk, drops the partial last chunk, and
  requires the next `BINP` header before accepting a chunk. Ranges with no complete chunk are rejected and
  retried with a larger window.

## 3. Acquisition results

| | wrongIsRight | nodes5000 | total |
|---|---:|---:|---:|
| range bytes | 256 MiB | 256 MiB | 512 MiB |
| complete chunks | 246 | 240 | 486 |
| positions read | 80,886,135 | 87,177,528 | 168,063,663 |
| kept after our filter | 61,230,159 | 64,208,208 | 125,438,367 |
| filtered out (in check / capture) | 9,038,039 / 10,617,937 | 8,086,990 / 14,882,330 | — |
| combined range file | 252,417,600 B | 251,678,426 B | 504,096,026 B |
| combined sha256 (prefix) | `0180c51d03b66ded…` | `24d4ee9f777c7fd5…` | — |

Full per-range offsets, headers, chunk counts, positions and sha256 are in `g1-manifest.json`. The 512 MiB
of range parts and the combined files are in `~/.cache/nexarch-mb-pilot/g1/` (993 MB with headers).

## 4. Finding: wrongIsRight shortfall (reported, not compensated silently)

The 16 wrongIsRight ranges yield **61,230,159** kept positions, not the 72M raw sample the plan assumed. At
the measured 4.7% corpus overlap and ~2% cross-source overlap, that is about **57.2M** unique positions —
**~2.8M short of the 60M share**. nodes5000 yields 64.2M kept, more than the 40M share needs.

**Proposed top-up:** two extra 16 MiB ranges for wrongIsRight (32 MiB) at offsets `size × 2/32` and
`size × 30/32` (gaps between the 16 existing ranges), expected +7.6M kept, enough to reach 60M after
dedup and trim. This keeps the **60/40 split and 4.67% mixture unchanged**; it only restores the approved
60M share. The top-up has not been downloaded; it needs approval.

## 5. Dedup correctness (resolved before G2)

- **128-bit key**: 25-byte canonical position (24-byte placement + side to move) → two independent 64-bit
  mixes. The 64-bit key is not used for dedup: its birthday bound at 2.14B positions is **0.11 expected
  collisions**. The 128-bit bound is **6.1e-21**. The full 25-byte key is available as an optional final
  check.
- **Bloom prefilter**: 4 GiB (2^35 bits), 12 hashes, over the 2,042,685,943 corpus positions. Calculated
  **FPR 3.1e-4**; expected false positives for 120M pilot keys **≈ 37,200**.
- **Positives are verified, not discarded**: a second corpus pass recomputes the 128-bit key and checks the
  candidate set; only keys present in both are dropped. **Potential loss of unique positions: 0** from Bloom
  false positives; 6.1e-21 from 128-bit collisions (0 with the full-key check).
- **Empirical check** (`dedup-design.json`): 3,956,296 audit records → 3,808,300 unique positions under the
  64-bit, 128-bit and full 25-byte keys alike. No collision was observed in the sample; the analytical bound
  covers the billion scale.

## 6. Status

- G1 complete. G2 (pilot conversion, 128-bit dedup, calibration, mixture manifest) **not started**.
- No training, no holdout or configuration changes, no h1024/E2-TM changes, no commit or push.
- Waiting for approval of the 32 MiB wrongIsRight top-up before G2.
