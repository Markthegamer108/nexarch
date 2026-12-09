# Trident v3 network: design and milestones

Goal: a network that is clearly stronger than Gen 5 **at Gen 5's inference speed** (or better). This is the
main strength lever; search work alone is +20..40, the survey puts a modern small net at +50..100.

## Reference ratings and the target

Stockfish 19 is about **3690 on CCRL 40/15**, **3800+ on CCRL Blitz**, and **~3905 on SPCC**. Our measured
gap is −221 Elo at 10+0.1 on this laptop, so a naive mapping puts Trident near **3470 CCRL 40/15** (top 40-50),
not near the top. The target is a real match win over full-strength Stockfish 19, not a list estimate. The
release stays closed until that happens.

To close ~220 Elo the plan needs the modern net (+50..100), the search/TM queue (+20..40), and then the full
multi-layer net trained at scale (+100..150) — which is the first configuration that could plausibly reach
the 3690 level. Beating it needs all of that plus testing volume.

Constraints: MIT engine; only MIT/CC0/WTFPL/Apache data and weights; no GPL/AGPL code, weights or data;
holdout never used for training or selection; every promotion gated by an SPRT at 10+0.1.

## What Gen 5 is

v1 features (768 inputs), hidden 1024, one output layer, 1.6 MB, about 1.5M nodes/s on this laptop,
`bench 12` = 643,392 nodes with the promoted search.

## v3 feature set, in build order

1. **Pawn-pair inputs (first milestone).** For each colour, each pair of pawns encodes their file relation
   (ordered file pair, 36 values), a 3-wide rank band relative to the pair's lead pawn (3 values), and the
   colour (2) — 216 inputs. Active features per position: one per pawn pair, capped at the 8 most advanced
   pairs per colour, so the accumulator cost stays bounded. Rationale: pawnocchio's pawn-pair idea is the
   best Elo-per-byte addition at the top; a 216-input version is a cheap first test of the whole pipeline
   (trainer -> export -> engine -> SPRT) before the bigger blocks.
2. **Threat inputs.** For each attacker→victim pair (own and opponent pieces), a feature keyed by attacker
   type, victim type, and a 3-wide file/rank relation (2 colours × 6 × 6 × 9 = 648 inputs), one feature per
   attack relation, capped at 24 per side. This is the single largest evaluation upgrade at 3600+.
3. **King buckets** (16 mirrored) with an input-bucket cache. Only if (1)+(2) keep ≥90% of Gen 5 NPS;
   otherwise stay at one bucket.
4. **8 material output buckets** (piece count), plus a small multi-layer head (16 -> 32 -> 1).
5. **int8 output / int16 FT**, AVX2 kernels; keep the FT int16 for accuracy, quantize the head to int8.

All feature definitions are our own encoding of published ideas, not copied code.

## Pipeline

- Extend the trainer `FeatureSet`/`decode` for the new feature blocks; extend the NXNN format (version 3)
  with an input-block descriptor; extend the engine loader, accumulator update and `nnuecheck`.
- Alternative for speed of iteration: train with **Bullet** (MIT) using HalfKAv2_hm + threats + pawn pairs,
  then write a converter to NXNN v3 and implement inference. Choose after a one-week spike on the trainer
  extension; Bullet is the fallback if our trainer becomes the bottleneck.
- Data: **Renegade 8.4B CC0 self-play**, **Astra ~12B MIT**, our own self-play and graded games; validation
  on the frozen set (diagnostic only) and the on-distribution set built from real games.
- Training: 1024 hidden, 8 output buckets, WDL 0.4, LR schedule with full annealing; 1-4 passes over a
  1-3B-position subset for the first pilot; scale after the gates.

## Gates (each milestone)

1. `nnuecheck` all match; perft suite passes.
2. NPS >= 90% of Gen 5 on a pinned, idle machine (bench and in-game).
3. Fixed 100k-node screen vs Gen 5: >= +20 Elo point estimate.
4. 10+0.1 exact-LLR SPRT [0, 10] vs the current default, zero time forfeits.
5. On-distribution error (SF19 WDL labels) improves; the frozen set is reported only.

## Milestones

| # | deliverable | expected | cost |
|---|---|---|---|
| M1 | pawn-pair block (216 inputs) end to end, 50M-position pilot | pipeline proof, 0..+10 | $0-2 |
| M2 | threat block (648 inputs), 200-500M-position run | +20..50 | $2-10 |
| M3 | king buckets with cache + 8 output buckets + int8 head | +10..30, NPS kept | $5-15 |
| M4 | full run on 1-3B positions, multi-pass | +50..100 total | $20-60 |

Each milestone is a separate approved training run; nothing is published until the engine beats full
Stockfish 19 at 10+0.1.

### M1 status (2026-12-06)

The engine side exists (`docs/nnue-v3.md`): a compact 1,536-feature pawn-pair block, NXNN v3, `nnuecheck`
coverage, and a zeroed branch that reproduces Gen 5's `bench 12` node count exactly (643,392). Three layouts
were measured on `bench 14` (2,113,294 nodes, pinned, CPU seconds):

- **Rows in the accumulator**: 71% of Gen 5 NPS (pawn moves touch ~16 rows of 1024 per perspective). Rejected.
- **Narrow branch evaluated per node**: 79% at width 16, 71% at width 64. Gate 2 not met. Rejected.
- **Narrow branch inside the accumulator (incremental)**: 91% at width 16, 88% at width 32, 82% at width 64.
  Gate 2 (>= 90%) is met at **pp_hidden = 16**.

Conclusion: the incremental narrow accumulator makes the pawn-pair block affordable. M1 is unblocked at
`P = 16`; the remaining work is trainer-side (`FeatureSet` pp indices, v3 export, warm start with a zeroed
branch) and a 50M-position pilot. The threat block (M2) reuses the same accumulator/branch machinery and is
still where the +20..50 lives.

### M2 status (2026-12-06)

Owner decision after the M1 gate: **skip the M1 pilot and go straight to threats** (M2), because the expected
pawn-pair gain was 0..+10 Elo for a full training run, while threats were the item with +20..50.

Feature choice: **pawn and knight attackers only**. Full threats including sliders measured ~70% of Gen 5 NPS on
`bench 14`; almost all of the loss was the per-move attack enumeration (magic lookups on every changed square),
not the weight math. The 648-row format is fixed for both, so sliders can be added later without a format change
— the slider rows simply stay inactive. Rejected for M2.

Engine side (`docs/nnue-v4.md`), done and verified:

- NXNN v4 loader/format, `threat_index` / `threat_victims` / `threat_active` / `block_refresh`;
- incremental `threat_changes` / `threat_apply` (dirty pieces' victim lists ± enemy pawn/knight attackers of
  changed squares), computed once per move and indexed per perspective;
- `nnuecheck` all match on random play out of book (23,542 moves including 820 promotions, 8 en passant,
  20 castling) with a random v4 net, and a zeroed branch reproduces Gen 5's `bench 12` = 643,392 nodes exactly;
- NPS on `bench 14` (pinned CPU seconds): 91% at P = 16, 87% at P = 32, 82% at P = 64. Gate 2 met at **P = 16**.

Trainer side, done and verified: `--block threats` (vectorised `decode_threats`), v4 checkpoint config,
`quantize`/`export`/`read_nnue`, and warm start from a v1/v2 checkpoint with the branch zeroed. `tools/nnue_parity.py`
now also compares threat features and gives **exact** trainer-vs-engine integer equality; three feature bugs were
found and fixed by it (see `docs/nnue-v4.md`).

Remaining M2 work: the approved pilot run (Gen 5 warm start, cloud only), then gate 3 (fixed 100k-node screen,
>= +20 Elo) and gate 4 (10+0.1 exact-LLR SPRT [0, 10], zero time forfeits).

## Game-logging pipeline (owner's idea)

- Every bot game is saved as PGN; a scheduled job converts new games to the 32-byte format, labels quiet
  positions with Stockfish 19 (WDL at 50k nodes), and adds them to an **on-distribution validation set**
  (never to training).
- Reports: Elo by opening, colour, time control, opponent rating; time-forfeit and low-clock analysis;
  positions where the engine's move differs most from SF19. These feed search/TM priorities, not net labels.
- Games of other engines (CCRL/TCEC PGNs) are used the same way — validation and opening/policy analysis.
  Their databases are checked for terms before any use beyond analysis; no net training on them.
