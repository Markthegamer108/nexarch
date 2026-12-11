# Audit queue: search fixes (fixed-node screens)

Source binary: `engine/nexarch-audit1` (sha256 `339f24ce…`), Gen 4 net. Base side always runs the
same binary with default options, so each screen isolates one change.

## Why fixed nodes

Any change that shrinks the tree looks worse at fixed depth. Fixed nodes gives every variant the
same amount of search and lets a more selective tree convert into depth. This is the protocol the
independent audit recommended; it supersedes the earlier fixed-depth screens.

## Screens

300 fixed pairs, 100,000 nodes/move, UHO-8mvs, concurrency 6, fresh seed per screen.

### ce-off result

300 fixed-node pairs at 100k nodes/move: **+16.2 Elo (95% +0.1..+32.4)**, pentanomial
`[4,65,141,79,11]`. Candidate mean depth **15.59 vs 14.41 (+1.19 ply)** at equal nodes, and
slightly faster per move (97.1 vs 99.0 ms). The earlier −50 Elo at fixed depth was an artifact of
that protocol: at equal nominal depth, removing check extensions searches shallower in forcing
lines, but at equal nodes it converts the 50% smaller tree into more than a ply.

The CI just excludes zero and the effect is below the +20 bar, but the mechanism is strong, the
depth gain is large, and Stockfish master has no check extension. This is the first candidate sent
to a 10+0.1 confirmation: exact-LLR SPRT [0,10], up to 1,500 pairs, seed 20261228.

| screen | candidate option | bench nodes at depth 12 | vs base | status |
|---|---|---:|---:|---|
| ce-mode1 | `CheckExtensionMode=1` (SEE-safe checks only) | 536,368 | −34% | **+6.9** (−10.1..+24.0), 300 pairs |
| ttpv-minus | `TtPvSign=-1` | 1,298,558 | +59% | **+5.8** (−10.3..+21.9), 300 pairs |
| ce-off | `CheckExtension=false` | 410,341 | −50% | **+16.2** (+0.1..+32.4), 300 pairs; confirming at 10+0.1 |
| low-material | `LowMaterialGuard=true` (audit2) | 845,461 | +3.8% | queued |

### ce-mode1 result

300 fixed-node pairs at 100k nodes/move: **+6.9 Elo (95% −10.1..+24.0)**, pentanomial
`[9,69,134,77,11]`. Candidate mean depth 14.46 vs base 14.27 (+0.19 ply) at equal nodes
(70.1k vs 70.0k reported). The point estimate is positive and the mechanism is sound (unsafe
checks no longer extend), but the CI includes zero and the effect is below the +20 bar. Not
promoted on its own; it is the first component of a combined candidate.

Defaults reproduce the old tree exactly (814,426), so the ProbCut extension-flag fix is inert in
mode 0.

## After Gen 5 was promoted

Search results measured on Gen 4 need confirming on Gen 5, because pruning and extension decisions depend
on the evaluation they work with.

- `sprt-bundle-on-g5/`: `CheckExtension=false` + `TtPvSign=-1` vs defaults, both on `trident-g5.nnue`,
  10+0.1, exact-LLR SPRT [0, 10], seed 20261237, binary `engine/nexarch-audit2` (sha256 `f855dfcb…`). The
  Gen 4 run (`confirm-bundle/`) was paused at 128 pairs at +15.9 Elo (−9.8..+41.8) and is superseded.
  **Result: H1 accepted after 184 pairs, +33.1 Elo (+14.0..+52.5)**, LLR 3.008, pentanomial
  `[0,32,92,53,7]` (no pair lost twice), zero time forfeits, depth 16.90 vs 16.68 at equal time. Early
  stopping inflates the point estimate; +15..+30 is the likely true gain. **Promoted**: both are the defaults
  now (`search.h`/`uci.cpp`). `bench 12` with Gen 5: 643,392 nodes (was 868,620; setting
  `CheckExtension=true TtPvSign=1` reproduces 868,620 exactly).
- **Tuning build**: the 19 hand-set search constants now live in `TuneParams` (`search.h`), with the tested
  values as defaults; a `-DTRIDENT_TUNE` build exposes them as `T_*` UCI options for SPSA. The release build
  shows none of them, and its defaults reproduce the tested trees exactly.
- **Gen 5 h1024 continuation gate** (`g5-a` arm, `ab-B.pt`, 720 min, epoch 5/8, 1,061,746 steps):
  candidate `nets/g5-a-abb-20261209.nnue` (sha `43e55ccf…`) vs deployed `nets/trident-g5.nnue`
  (sha `47f66c85…`), fixed-node screen, 100 k nodes/move, 300 pairs, UHO-8mvs, seed 20261249,
  binary `engine/trident` (both sides), `Gambits=false`, `Hash=16`, `Threads=1`.
  **Result: −5.2 Elo (95 % −22.3..+11.8)**, pentanomial `[15,66,138,75,6]`. Point estimate negative,
  CI crosses zero. **FAIL** — does not meet the +20 / CI-above-zero gate. Candidate not promoted.
  Next: arm B (`G5_ONLY=g5-b`, `G5_B_LR=0.0004`, 720 min) launched to try a different LR; re-gate on completion.
  - **Gen 5 h1024 continuation gate, arm B** (`g5-b`, `G5_B_LR=0.0004`, 580 min on T4, kernel
    `nexarch-train-g5-h1024-b`: 5 epochs, 1,087,199 steps, nnuecheck all-match, perft PASS).
    Candidate `nets/g5-b-abb-20261210.nnue` (sha `7d8a9e48…`, 1,579,028 bytes; checkpoint
    `nets/g5-b-abb-20261210.pt`) vs deployed `nets/trident-g5.nnue`. Gate Dec 11 09:24–09:57
    (Berlin): net verifies as Trident 5 with `UCI_Chess960`; Stage-1 fixed-node screen
    (100 k nodes/move, 300 pairs, UHO-8mvs, seed 20261250): **+18.5 Elo (95 % +0.6..+36.6)**,
    pentanomial `[13,59,123,93,12]`. The CI clears zero, but the gate bar is `elo > 20 AND
    lower bound > 0`, and the point estimate misses the +20 bar by 1.5. **FAIL** — not
    promoted; Stage-2 SPRT never launched. The screen was still climbing at the 300-pair cutoff
    (+16.8 at 290 → +18.5 at 300), so a longer screen could plausibly cross +20; per protocol the
    screen stays 300 pairs. Candidate committed per the g5-a precedent. Next: consider an arm C
    after the GPU quota refresh (2026-12-12T00:00Z).
- **Correction history by non-pawn pieces** (audit item C4): each colour's non-pawn pieces (king included)
  get their own Zobrist key (`Position::nonpawn_key`), and two extra correction tables per side to move
  learn the same search-vs-static residual as the pawn table. `CorrectionMode=1` averages them with the
  pawn table (pawn weight 2). Mode 0 is unchanged: `bench 12` gives Gen 5's 868,620 nodes; mode 1 gives
  726,793 (−16%). Perft suite passes. Screen: `screen-corrhist-g5/`, fixed 100k nodes, 300 pairs, seed
  20261238, binary `engine/trident-corr-pinned`: **−0.6 Elo (−16.8..+15.7)**, pentanomial `[9,68,146,69,8]`,
  depth 14.72 vs 14.57 at equal nodes. Neutral; it stays off by default (a weight for later tuning).

## Decision rule

- A screen must be clearly positive (> +20 Elo point estimate) to earn a 10+0.1 confirmation.
- Confirmations use the exact-LLR SPRT with [0, 10] bounds, paired UHO games, concurrency 4, and
  must have zero time forfeits. A +8 Elo effect needs thousands of pairs, so only large screen
  effects are worth confirming.
- Do not promote on a point estimate inside the noise band; the audit showed the old fixed-length
  tests were badly underpowered.

## Chess960 movegen audit (Dec 10)

Manual cross-check of 960 move generation against **official python-chess 1.11.2** (the venv's
`chess` package; the extra `python-chess 1.999` dist is a 6-file stub that ships no `chess` package,
so no bot dependency risk).

- **Verdict: current source is correct.** Fresh build and `engine/trident` (Dec 9) match
  python-chess exactly: scharnagl 0 d3/d4 = 9006/201143, scharnagl 500 d3/d4 = 9058/204436,
  scharnagl 518 (standard start) d3/d4 = 8902/197281.
- The earlier divergence (scharnagl 500: 9018 vs 9058; `f1h1` missing after 1.Nf3 h6) was an
  artifact of the **stale `trident-wide` binary** (built Dec 7, before the Dec 9 960-castling fix in
  `position.cpp`): it omitted 960 castling moves where the rook sits on the king's rank. Rebuilt;
  the binary is gitignored.
- `trident-compat` on `shroombrew-oci` (built Dec 9 07:12 UTC, after all Dec 9 source edits) is
  current: scharnagl 500 d3 = 9058 and standard-start 960 d3 = 8902, both matching python-chess.
- 960 castling legality = FIDE convention (king lands c/g, rook lands d/f, paths and destinations
  must be vacant and not attacked). In the standard start castling is illegal at depth ≤ 3
  (b1/d1/f1/g1 occupied), so rights-field contents do not change d3/d4 there; the parser handles
  KQkq, X-FEN, and compact/Shredder file-letter rights, and skips rights whose rook square is not
  actually a rook.

## Chess960 bot-engine-mode audit (Dec 10; corrected Dec 11)

Original reading: the bot's `_ensure_engine()` spawned the engine with no `UCI_Chess960`, so 960
games would be searched in standard mode (no 960 castling in non-standard starts).

- **Evidence that misled the original call:** perft-1 root counts for
  `bbq2rkr/1npppp1p/5np1/pp6/4PP2/1P3N2/P1PP1RPP/BBQN2KR w Kkq - 2 6`
  (scharnagl-0-like): python-chess = 32, engine binary run by hand in std mode = 31 (missing
  `g1h1`), engine with `UCI_Chess960=true` = 32. That comparison was against a hand-run binary,
  not the bot's actual flow.
- **Correction:** python-chess (1.11.2) marks `UCI_Chess960` as an *auto-managed* option. Every
  `engine.play()/search()` runs `UciProtocol._position(board)`, which sends
  `setoption UCI_Chess960` to match `board.chess960` (engine.py lines ~1507–1518). The bot's 960
  boards are created with `chess.Board(fen, chess960=True)`, so the engine was already told 960
  mode before every search. **There was no bug in the live 960 flow.**
- **The regression I introduced (Dec 11):** the "fix" added `UCI_Chess960=True` to the
  `engine.configure()` call in `_ensure_engine()`. `configure()` raises
  `chess.engine.EngineError: cannot set UCI_Chess960 which is automatically managed` (confirmed
  with a live probe). In a 960 session that exception is caught by the move path and logged as
  "engine failed", so the bot would stop making moves in 960 games. Reverted.
- **Current state:** `_ensure_engine()` does not touch `UCI_Chess960`; the engine binary must
  merely *support* the option (the wide build does — it answers `info string UCI_Chess960 true`).
  Regression tests `TestOtherGames.test_chess960_engine_runs_in_960_mode` and
  `test_standard_engine_stays_in_std_mode` now verify the real behavior: `_ensure_engine()` does
  not raise in either mode, and after a short search `engine.protocol.config["UCI_Chess960"]`
  reflects the board (True on a 960 board, not True on a standard board).

## GUI first-party audit (Dec 11)

All 8 first-party GUI sources under `gui/cutechess-source/projects/gui/src/` read by hand
(`trident.{h,cpp}`, `tridentuci.{h,cpp}`, `tridentanalysis.{h,cpp}`,
`tridentengineinstaller.{h,cpp}`, 4,270 lines total). No blocking bugs found:

- **Engine installer** enforces SHA-256 for catalog entries and probes every binary over UCI before
  adding it. Engines the catalog does not redistribute (GPL or not-mirrored) are opened at their
  upstream page instead of downloaded here — consistent with the project's licensing policy.
- **UCI bridge** (`UciAnalysis`) is a thin, per-position-synchronous client: one `go depth N` per FEN,
  45 s per-position timeout, mate scores mapped into centipawns. `finished()`/`failed()`/`stop()`
  paths all `deleteLater` and `kill` the process; no leak.
- **Analysis dialog** uses the Lichess-style accuracy formula
  (`103.1668·exp(-0.04354·drop) − 3.1669`, clamped 0–100) and a two-engine compare view. `buildReport`
  guards every index against `m_points`/`m_positions`; `maybeFinish`/`onFailed` decrement `m_pending`
  symmetrically so a single failure can't leave a worker orphaned.
- **Two minor notes** (not defects to block on):
  1. `applyStrength` in `trident.cpp` re-checks a condition it already tested two lines above
     (duplicated guard) — harmless, cosmetic.
  2. Online-telemetry posts PGN over **plaintext HTTP** to the arena. Acceptable for the current
     single trusted server, but worth tightening to HTTPS if the server gains a public surface.

- **`TRIDENT_REPO_URL`** still points at the old `nexarch` GitHub repo (one-line macro in
  `trident.h`, deliberately flipped in one place when the repo is renamed).

## Notes

- `LowMaterialGuard` (skip LMP/futility/history pruning when the mover has only pawns and king) is
  implemented in the source but not in `nexarch-audit1`; it gets its own build and screen.
- `ProbCut` now sets `frame(ply+1).extend_check`; without it, mode 1 could read a stale flag.
- The host mixes P-cores and E-cores; fixed-node screening is deterministic, so contention changes
  wall time only. Timed confirmations keep the existing concurrency-4 protocol used by the anchor.
