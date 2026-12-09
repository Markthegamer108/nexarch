# Gen 5 promotion: ab-B vs Gen 4

## Candidate

`ab-B` from the Gen 5 A/B (`nexarch-g5ab-output:/g5ab-2026-12-03/`, sha256 `47f66c85…`): Gen 4's architecture
(v1 features, hidden 1024, one output), 750,000 steps × 8,192 ≈ 6.1B positions on the 28-file corpus
(2.14B positions): Leela T80 Jan–Mar 2024, Lichess evaluations, fishnet 2025-01, graded g3, self-play, and
the 100M-position Stockfish master-binpack pilot. It was trained on 2026-12-03 and never played until today;
it had been set aside on float frozen loss (see `../net-diagnostics/README.md`).

## Evidence

| test | result |
|---|---|
| on-distribution set (25k positions from Gen 4's games, SF19 WDL labels) | MSE −12.8% vs Gen 4 (−13.8..−11.8), Spearman 0.913 vs 0.892 |
| frozen set, engine (quantized) loss | 0.006495 vs Gen 4 0.006650 (−2.3%) |
| fixed 100k nodes, 300 pairs (seed 20261234) | **+23.2 Elo (+5.3..+41.2)**, equal ms/move |
| **10+0.1 SPRT [0, 10], exact LLR, α = β = 0.05 (seed 20261236)** | **H1 accepted after 148 pairs: +56.8 Elo (+32.9..+81.3)**, LLR 2.970 |

SPRT details: pentanomial `[2,23,55,61,7]`, 296 games, zero time forfeits, binary `engine/nexarch-netpromo`
(sha256 `82e2db45…`), nothing else running. Mean ms/move 227.5 (ab-B) vs 231.3 (Gen 4); mean depth 16.79 vs 16.47.

The SPRT stopped early on a strong run, which biases its point estimate upward; the fixed-node screen
(+23.2) is the less biased number. The true gain is most likely +25..+55 Elo. The decision itself (at least
+10 with 95% confidence) is sound.

## ab-A vs ab-B

The other A/B arm (`ab-A`, same corpus without the master-binpack pilot) also beat Gen 4 at fixed nodes
(+35.8 at 180 pairs, stopped). Head-to-head at fixed 100k nodes, 300 pairs, seed 20261239
(`screen-abA-vs-abB-nodes/`): ab-A **+4.1 Elo (−12.3..+20.4)** over ab-B, pentanomial `[7,68,147,67,11]`,
equal speed. No measurable difference, so ab-B stays as Gen 5: it passed the timed SPRT and has the better
endgame evaluation on the on-distribution set.

## Promotion (working tree, not committed)

- `nets/trident-g5.nnue` = ab-B (sha256 `47f66c85…`); `nets/current.nnue` → `trident-g5.nnue`.
- `gui/engines.json` points both entries at `nets/trident-g5.nnue`; the installer already prefers it.
- Gen 4 stays as `nets/trident-g4.nnue` / `nets/nexarch-g4.nnue` (sha256 `a3f723e0…`).
- `bench 12` with Gen 5: **868,620 nodes** (Gen 4: 814,426). `nnuecheck 20`: 32,580 moves, all match.
- A ready-to-use folder for GUIs and lichess-bot is at `/home/mark/Trident/` (outside the repo).

Licences: the training data includes Leela T80 and the Stockfish master-binpack pilot, both ODbL; a released
network carries the ODbL notice in `CREDITS.md`.
