# Why bigger networks have not beaten Gen 4: diagnostics

Since Gen 4, every larger network (Gen 5 h2048, v2 h1024, v2 h4096) has lost to Gen 4 at equal time.
These checks look for causes other than the measured speed tax before money is spent on a proof run.

## 1. Engine-side (quantized) loss, quantization error and scale

`qdiag.py`, frozen set `eval-g5-ab.bin` (201,441 positions, WDL 0.4). "Quant" is the engine's exact
integer arithmetic on the exported `.nnue`; "float" is the trainer's `.pt` model. `k` is the logistic
scale that minimises the loss (k < 1: evaluations are too large for the targets). Slope is each network's
quantized eval against Gen 4's (through the origin, |cp| <= 800). Results: `qdiag-frozen.json`.

| net | float loss | quant loss | quant vs Gen 4 | mean quant error | k (quant) | slope vs Gen 4 |
|---|---:|---:|---:|---:|---:|---:|
| Gen 4 (v1 h1024) | 0.006508 | **0.006650** | — | **−10.8 cp** | 1.012 | 1.000 |
| Gen 5 h2048 (v1) | 0.006409 | 0.006352 | −4.5% | +9.4 cp | 0.962 | 1.037 |
| v2 h1024 @144k | 0.006402 | 0.006390 | −3.9% | +6.8 cp | 0.954 | 1.043 |
| v2 h4096 @261k | 0.006386 | 0.006401 | −3.7% | +0.6 cp | 0.931 | 1.067 |

Per-phase `k` (quantized):

| net | opening | middlegame | endgame |
|---|---:|---:|---:|
| Gen 4 | 0.974 | 0.997 | **1.167** |
| Gen 5 h2048 | 0.894 | 0.955 | 1.131 |
| v2 h1024 | 0.892 | 0.945 | 1.119 |
| v2 h4096 | 0.871 | 0.919 | 1.114 |

Findings:

1. **Gen 4 loses 2.2% of its loss in the integer conversion**, almost all of it a constant −10.8 cp shift
   for the side to move. Its `.nnue` is an exact quantization of its `.pt` (all arrays equal), so the shift
   comes from rounding the output weights (QB = 64 gives about 7 bits). The newer networks have shifts of
   +0.6 to +9.4 cp. The shift can be removed for free through the output bias.
2. **In engine terms the newer networks are 3.7–4.5% better than Gen 4**, more than the float comparison
   showed (1.5–1.9%). Their losses at equal time are therefore not explained by worse evaluation.
3. **The newer networks are 4–7% hotter than Gen 4**, most of all in the opening (k 0.87–0.89 vs 0.97).
   The search's margins were tuned on Gen 4's scale.
4. **Every network's endgame evaluations are too small** (k 1.11–1.17). Output buckets did not fix this in
   the v2 networks. Weight clipping is not the cause: only 0–0.4% of output weights sit at the ±1.98 clip.

## 2. Screens (fixed 100k nodes, 300 pairs, same binary both sides)

| screen | change | result (95%) | depth cand/base |
|---|---|---|---|
| `screen-g4-biasfix` | Gen 4 with the −10.8 cp offset removed (out_b 612 → 1051); quant loss 0.006650 → 0.006530 | **+11.6** (−4.3..+27.5) | 14.39 / 14.34 |
| `screen-h1024-scaled` | v2 h1024 scaled ×1/1.0433 to Gen 4's scale (offset moved +6.8 → −2.1 cp), vs itself unscaled | **−2.3** (−18.4..+13.7) | 14.38 / 14.44 |

Neither change is significant. The h1024 screen read −41 Elo at 110 pairs and finished at −2.3, so the
early "the search is very sensitive to the constant offset" reading was noise. The bias fix is cheap and
moves the quantized loss most of the way back to the float loss; it is worth folding into every export,
but it is not by itself a measured gain. Tempo variants (+10/+20 cp) were prepared
(`g4-tempo10.nnue`, `g4-tempo20.nnue`) and not screened: the effects are below what 300 pairs resolve.

## 3. On-distribution validation set

`make_ondist.py`: 25,000 quiet, unique positions from Gen 4's own games (self-play A/Bs and games against
Stockfish 19; 147,986 quiet candidates, 144,662 unique), each labelled with Stockfish 19's expected score
(WDL) at 50,000 nodes. `ondist_score.py` fits each network's own scale k before comparing, so the error
measures judgement rather than units; Spearman correlation is scale- and offset-free. `ondist-scores.json`.

| net | Spearman vs SF19 | MSE at own k | vs Gen 4 (95%) | k |
|---|---:|---:|---|---:|
| Gen 4 | 0.8922 | 0.033778 | — | 2.52 |
| Gen 4 bias-fixed | 0.8922 | 0.033989 | +0.6% | 2.51 |
| Gen 5 h2048 | 0.9165 | 0.028538 | **−15.5%** (−16.7..−14.3) | 2.45 |
| v2 h1024 | 0.9146 | 0.028356 | **−16.1%** (−17.4..−14.7) | 2.45 |
| v2 h4096 | 0.9225 | 0.025943 | **−23.2%** (−24.8..−21.6) | 2.45 |

On the positions the engine actually plays, the Gen 5 networks are far better evaluators than Gen 4 —
much more than the frozen set showed (1.5–4.5%). Gen 5 training did produce better judgement; what failed
was converting it into game results. All Gen 5 networks paid a speed tax, so the next test is v2 h1024
against Gen 4 at fixed nodes (`screen-h1024-vs-g4-nodes`), where speed does not count.

(k ≈ 2.5 because Stockfish's WDL curve is much steeper than our sigmoid(cp/400); it is a common unit
conversion here, not a defect. The bias fix slightly worsens agreement with Stockfish's static view; its
value, if any, is in how the search uses the score, which only games measure.)

## 4. The Gen 5 A/B networks: Gen 4-sized, full data, never played

`nexarch-g5ab-output:/g5ab-2026-12-03/` holds both arms of the Gen 5 A/B: v1 features, hidden 1024 (Gen 4's
architecture and inference cost), 750,000 steps × 8,192 (≈6.1B positions), arm A on the 26-file Gen 5 corpus
(2.04B positions), arm B with the 100M master-binpack pilot added (2.14B). Both completed and pass
`nnuecheck`. No match in any experiment directory has used them.

| net | on-dist Spearman | MSE vs Gen 4 (95%) | frozen float | frozen quant | quant offset |
|---|---:|---|---:|---:|---:|
| Gen 4 | 0.8922 | — | 0.006508 | 0.006650 | −10.8 cp |
| ab-A | 0.9118 | **−12.4%** (−13.4..−11.5) | 0.006530 | 0.006511 | +4.9 cp |
| ab-B | 0.9134 | **−12.8%** (−13.8..−11.8) | 0.006569 | 0.006495 | +14.9 cp |
| Gen 5 h2048 | 0.9165 | −15.5% | 0.006409 | 0.006352 | +9.4 cp |

On float frozen loss the A/B networks look slightly *worse* than Gen 4, which is presumably why they were set
aside. In the engine's integer arithmetic they are 2.1–2.3% better on the same set, and on positions from the
engine's own games they are 12–13% better against Stockfish 19's judgement. The float frozen loss was the
wrong selection metric: it ignores Gen 4's quantization loss and under-weights the positions that matter.

### Does better evaluation convert into Elo? Yes, per node.

`screen-h1024-vs-g4-nodes`: v2 h1024 vs Gen 4 at fixed 100k nodes, 300 pairs, seed 20261232:
**+30.2 Elo (95% +12.3..+48.3)**, pentanomial `[10,50,140,78,22]`. At equal nodes the v2 network took
140.8 ms/move against Gen 4's 119.3 ms (+18%), the same speed tax that made it −19.1 at 10+0.1. So the
on-distribution gain (−16% MSE) is worth about +30 Elo per node; the king-bucket inference cost took more
than that back at equal time. The on-distribution measure predicts per-node strength; the float frozen
loss did not.

ab-A and ab-B have Gen 4's architecture, so they should get most of this gain (−12–13% MSE) with no speed
tax. Fixed 100k nodes vs Gen 4:

| screen | pairs | Elo (95%) | pentanomial | ms/move cand / Gen 4 | depth cand / Gen 4 |
|---|---:|---|---|---|---|
| `screen-abB-vs-g4-nodes` (seed 20261234) | 300 | **+23.2 (+5.3..+41.2)** | `[10,60,126,88,16]` | 124.1 / 124.9 | 14.54 / 14.32 |
| `screen-abA-vs-g4-nodes` (seed 20261235) | 184 (stopped) | **+35.8 (+13.4..+58.6)** at 180 | `[4,30,84,49,13]` | ~122 / ~122 | — |

Both beat Gen 4 at equal nodes with no speed tax — the first networks since Gen 4 to do so. They cannot be
told apart at this sample size. ab-B went to the promotion test first: it completed the screen protocol and
has the better endgame evaluation on the on-distribution set (endgame MSE 0.01726 vs ab-A 0.01817 vs Gen 4
0.01958). ab-A's screen was stopped to give the timed test an idle machine.

Promotion test: `../net-promo/sprt-abB-vs-g4/`, 10+0.1, exact-LLR SPRT [0, 10], α = β = 0.05, up to
1,500 pairs, seed 20261236, binary `engine/nexarch-netpromo` (sha256 `82e2db45…`, a pinned copy of
`engine/nexarch`), nothing else running.

## Proof-run recipe (follows from the above)

- Gen 4 inference cost: v1 features, hidden 1024, plus 8 piece-count output buckets (free at inference).
  The warm start `g4-ob8-warm.pt` is exactly Gen 4 (bench 12: 814,426 nodes, identical to Gen 4).
- Data: the Gen 5 files that exist locally (Lichess evaluations, graded g3, self-play) plus the
  Stockfish-generated master-binpack pilot (endgame-heavy). T80 and fishnet-2025-01 are not available on
  the second account.
- Export corrections applied afterwards, locally: remove the mean quantization offset per bucket, and
  match Gen 4's scale if `screen-h1024-scaled` shows the scale matters.
- Selection on the on-distribution set and quantized frozen loss; promotion only by SPRT at 10+0.1.
