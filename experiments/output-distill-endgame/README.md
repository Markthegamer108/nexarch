# Output-layer distillation of v2 h4096 into v2 h1024 — failed

Goal: capture the h4096 endgame gain at Gen 4 inference cost without a GPU run, by refitting only
the 8 piece-count output layers of the v2 h1024 warm start to the h4096 teacher.

Data: 37,589 unique positions from our own self-play PGNs (search-v1 A/B and the 60-pair gambit
match), 8 plies onward. Teacher: v2 h4096 step 261,514. Student: `g4-v2-h1024-warm.pt` with frozen
feature weights. Ridge regression per output bucket toward Gen 4's output weights; lambda chosen on
a 10 % self-play validation split.

| bucket (pieces) | train rows | lambda | self-play val MSE (prior → fit) |
|---|---:|---:|---:|
| 0 (3–5) | 3,223 | 10 | 0.0670 → 0.0291 |
| 1 (6–9) | 7,213 | 1 | 0.0722 → 0.0334 |
| 2 (10–13) | 5,915 | 10 | 0.0647 → 0.0329 |

The fit looked strong on self-play, but it does not transfer to the frozen eval:

| net | overall | opening | middlegame | endgame |
|---|---:|---:|---:|---:|
| Gen 4 | **0.006508** | 0.003064 | 0.007776 | **0.011277** |
| distilled h1024 | 0.007147 | 0.003422 | 0.008504 | 0.012400 |

Every phase got worse. Fitting the output layers cannot substitute for training the king-bucket
feature weights; the self-play distribution and the bounded output weights made the correction
overfit. The `.pt`/`.nnue` are kept only as a negative record (`/tmp/opencode/g5v2-h1024-distilled.*`).
