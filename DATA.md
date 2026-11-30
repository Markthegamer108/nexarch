# Position databases

Every source of chess positions with evaluations that is publicly available, what it costs, and what we can do with it.
Updated 2026-11-30.

## In the training pool

| Source | Positions | Size | Labels | Licence | Status |
|---|---|---|---|---|---|
| Lichess fishnet-evals 2025-01 | 435,613,130 | 14 GB | Stockfish, per position | CC0 | on Kaggle |
| Lichess evaluation database | 289,759,105 | 9 GB | Stockfish, per position | CC0 | on Kaggle |
| Lc0 T80 2024 Jan/Feb/Mar | 1,200,695,328 | 37 GB | Leela visits | ODbL-1.0 + DbCL-1.0 | on Kaggle |
| Gen 3 graded core | 33,516,621 | 1 GB | 33-engine panel + Lc0 | ours | on Kaggle |
| Gen 3/4 self-play | 83,101,759 | 2.7 GB | own search | ours | on Kaggle |
| AWS self-play 2026-11-23 | 1,189,526 | 38 MB | Gen 4 search | ours | on Kaggle |

## Being ingested now

| Source | Raw size | Usable estimate | Labels | Licence | Blocker |
|---|---|---|---|---|---|
| Lichess fishnet-evals, months 2013-01..2025-03 | 415 GB parquet | ~1B positions at `every=5`, ~4B at `every=1` | Stockfish | CC0 | disk throughput only |

## Audited, not acquired

### official-stockfish/master-binpacks (audit 2026-11-29)

Full audit: `experiments/GEN5-MB-PREACQUISITION-AUDIT.md`. Every position count below is an **estimate**
extrapolated from eight 4 MiB byte ranges per file (2.18–3.10 bytes/position), not an exact total.

| Measure | Estimate | Basis |
|---|---:|---|
| Total positions, 13 files | **≈ 108.8B** | 287.1 GB at the measured bytes/position |
| After our filter (in-check, capture, promotion removed) | **≈ 81.6B** | 65–77% keep rate per file |
| New distinct after exact corpus overlap | **≈ 72.5B** | 1.7–21.3% overlap per file |

- **Stockfish-generated files** (`nodes5000pv2_UHO`, `data_pv-2_diff-100_nodes-5000`, `multinet_pv-2_diff-100_nodes-5000`, `wrongIsRight_nodes5000pv2`, `wrongNNUE_02_d9`, `dfrc_n5000`): 2.2–5.2% exact corpus overlap, no opening positions, 47–69% of positions at ≤ 12 pieces.
- **Lc0-derived files** (`T60T70wIsRightFarseer`, `farseerT74/75/76`, `training_data_pylon`, `test80-2022-08`): 17–22% exact corpus overlap, i.e. substantially T80's own data from older runs.
- **Licence:** ODbL-1.0. Redistribution is permitted under the ODbL; a derivative database must stay ODbL, a released network needs the ODbL notice, and the conversion method must be published. No additional restriction was found; the earlier "redistribution terms" blocker was wrong.
- **Status (2026-11-30):** a bounded 100M-position pilot was approved and built in `experiments/mb-pilot/` (G1–G4): 60M `wrongIsRight_nodes5000pv2` + 40M `nodes5000pv2_UHO`, deduplicated and SF19-calibrated. It is arm B's extra input in the Gen 5 A/B (`experiments/gen5-ab/`), which has not run; it is **not** in the training pool. SF19 calibration of the three audited files is in `experiments/mb-calibration/`.

## Not yet usable

| Source | Size | Why not |
|---|---|---|
| Lc0 training data, test80 hourly tars | 12,686 tars, ~15 TB | raw tar of gz chunks, needs Leela's rescorer, not binpack |
| Lc0 test79 / test78 / test71 / test60 tars | thousands of tars | same |
| Chessmont open database | 1.35B FENs | positions only, no evaluations |
| Lichess standard games | ~6B positions | positions only, no evaluations |
| Lichess puzzles | ~5M | has solutions, no evaluation |
| Syzygy tablebases (6-piece) | ~150 GB | perfect endgame labels, but needs endgame selection |
| CCRL / CEGT / Caissabase PGNs | hundreds of GB | positions only, no evaluations |

## Community sets on Hugging Face, smaller and lower value

| Dataset | Size | Columns | Note |
|---|---|---|---|
| mateuszgrzyb/lichess-stockfish-normalized | 6.6 GB | fen, depth, cp, mate | CC-BY-4.0, overlaps fishnet |
| blue-prince/chess-1b-positions | 16.5 GB | fen, best_move, depth, eval_cp, mate_in | many null labels |
| ssingh22/chess-evaluations | 16.3 GB | MCTS + evals | Leela-style, small |
| ababoin07/chess_positions_depth_14 | ~100M rows | FEN, score text | single-column text, slow to parse |
| AGundawar/chess_position_evaluations | 10M-100M | CSV | apache-2.0, unverified depth |

## What matters

1. **Stockfish's own binpacks are the largest existing-SF source we do not use.** The Stockfish-generated
   files are the useful part: 5000-node self-play, 2–5% corpus overlap, late-game heavy. The Lc0-derived
   files are older T80-family data (17–22% overlap) and are not recommended. Labels need a per-file SF19
   calibration; see `experiments/mb-calibration/`.
2. **fishnet at `every=1` is 5x bigger than what we are taking.** We are currently sampling 1 in 5 rows; the cost of taking all of them is 5x the download and 5x the Kaggle datasets.
3. **Raw Leela tars are 15 TB and need a different converter.** Worth writing only if the first two run dry.
4. **Unlabelled position sets are not training data.** They become training data only after someone searches them, at engine cost.
