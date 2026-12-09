# Trident Aggressive: Patricia fine-tune of Gen 5

Pre-registered in `nexarch-g5ab/experiments/gen5-ab/PATRICIA-STYLE-PLAN.md`; run on the second Modal
account as `cloud/modal_style_trident.py`, run `style-g5-2026-12-05`.

## Recipe

- Base: Gen 5 (`ab-B`) weights only; fresh optimizer, new fixed-step plan.
- 20,000 steps × 8,192, lr 5e-6, WDL 0.4, snapshots at 10k and 20k.
- **aggressive**: 64,421,053 Patricia v2 positions (MIT, audited 0 eval / 0 holdout overlap) + the same
  number of replay positions from the Gen 5 corpus, 50/50 by position count.
- **control**: replay only, so the difference between the arms is the Patricia data.
- Cost: one L40S pair for ~9 minutes, about $1. Both arms completed 20,000 steps.

Artifacts: `trident-nnue/build-nets/archive/style-g5-2026-12-05/` (nets, checkpoints, logs, SHA256SUMS).
Both pass `nnuecheck`.

## Diagnostics (frozen eval is diagnostic only; it does not select anything)

| net | quantized frozen loss | vs Gen 5 | on-distribution MSE vs Gen 5 (95%) | Spearman | eval offset |
|---|---:|---:|---|---:|---:|
| Gen 5 (base) | 0.006495 | — | — | 0.9134 | +14.9 cp |
| **aggressive** | 0.007439 | **+14.5%** | **+7.5% (+6.4..+8.6)** | 0.9007 | −17.6 cp |
| control | 0.006489 | −0.1% | −0.4% (−0.6..−0.3) | 0.9133 | +9.8 cp |

The aggressive net's damage is concentrated in the **opening** (frozen loss 0.004360 vs 0.003034, +44%);
middlegame +11%; endgame is slightly better (0.010935 vs 0.011053). The control shows the low-rate
fine-tune itself is neutral, so the change is the Patricia data, not the extra training.

## Strength and style tests (pre-registered)

Fixed 100k nodes, 300 pairs each, paired openings, same search (`engine/trident`, Gen 5 defaults):

- `screen-aggressive-vs-g5/`: aggressive vs Gen 5, seed 20261241
- `screen-control-vs-g5/`: control vs Gen 5, seed 20261242

Style metrics (`nexarch-g5ab/.../style_metrics.py`, pre-registered definitions) are computed on the same
PGN for both engines (`--engine cand` and `--engine base`), so every style number is a paired comparison in
identical games.

Decision rule: promote the aggressive net as **an optional net** (never the strength default) only if the
strength lower bound is at or above −10 Elo vs Gen 5 and at least one style metric improves by ≥20% relative
with a bootstrap CI excluding zero, and the decisive rate does not fall. Otherwise it stays an experimental
net and the labels/mix are audited before more spend.

## Result: failed, not promoted

| vs Gen 5, fixed 100k nodes, 300 pairs | Elo (95%) | depth | ms/move |
|---|---|---|---|
| aggressive (seed 20261241) | **−82.6 (−102.0..−63.7)** | 14.56 vs 14.66 | 148.3 vs 148.0 |
| control (seed 20261242) | −4.1 (−19.8..+11.6) | 14.89 vs 14.85 | 144.8 vs 144.4 |

The control is neutral, so the −83 is the Patricia data, not the low-rate training.

Style metrics on the aggressive match's 600 games, both sides in identical games:

| metric | aggressive | Gen 5 | relative |
|---|---:|---:|---:|
| sacrifice rate | 43.2% | 42.5% | +1.6% |
| sound sacrifice rate | 40.2% | 38.7% | +3.9% |
| early attack rate | 65.8% | 61.8% | +6.5% |
| short wins (≤30 moves, / wins) | 3 of 99 (3.0%) | 3 of 239 (1.3%) | same count |
| decisive rate | 56.3% | 56.3% | same games |

So the net loses 83 Elo (lower bound −102, against a −10 bar) and shows only single-digit style changes, with
no absolute change in short wins. **Not promoted; archived only.**

Why it failed: 50% of the training positions were labelled by a weaker, stylized engine (Patricia 5.1, about
3490 CCRL), and 20,000 steps at lr 5e-6 moved the whole feature transformer. The frozen loss says the damage
is in the opening (+44%), where the Patricia filter's attacking positions are least representative. UHO
openings already produce sharp play for both nets (Gen 5's own sacrifice rate is 42.5%), so there was little
style headroom left for the aggressive net to occupy even if it had kept its strength.

## Owner decision (2026-12-06): Patricia is out

"If Patricia makes it worse, leave her out." The Patricia data has been removed from the active training
volume and local staging; the failed networks moved to
`trident-nnue/build-nets/archive/rejected/style-g5-2026-12-05/` with a `DO_NOT_USE.txt`, and the cloud run
outputs were deleted. The default Gen 5 network never contained Patricia data and is unchanged. Aggression,
if wanted, is delivered by the gambit book or an opening repertoire instead.

## If a style net is tried again (without Patricia)

- Use Patricia's **filter 11** data (tiered sacrifices, newer than the v2 filter 9) and a much smaller share,
  **10-20%**, at lr **1e-6** for **5-10k steps**, with a replay-only control at the same settings.
- Evaluate style in a **balanced opening book** as well as UHO; UHO forces sharp play and hides style.
- Promote only on the same pre-registered rule. Otherwise, aggression is better delivered by the gambit book
  or an opening-repertoire selector, which cost no strength (the 60-pair gambit test: −2.9 Elo, 95% −38..+33).

