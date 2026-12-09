# Lichess play audit, 2026-12-06

Why: Trident was losing to 2900–3100 bots, live logs showed shallow depths (d8–d16) and repeated
`engine failed: engine event loop dead`, and some games ended on time. This audit separates three
questions: does the engine crash, are there single-move disasters, and how much does load cost depth?

## Data

`games/trident-games.pgn` on `shroombrew-oci`, copied at 2026-12-06 20:20: 106 finished games
(100 standard, 6 chess960), 94 normal, 9 time forfeit, 3 abandoned. Three abandoned games have no
moves and are not scored.

## Findings

**1. The engine does not crash.** All 6 `engine event loop dead` / `process died unexpectedly
(exit code: -15)` events in the journal are immediately preceded by `Stopping trident-bot.service`.
`systemd` sent SIGTERM because the service was restarted for a deploy; `NRestarts=0`. The deaths are
symptoms of deploys, not a fault in the engine or the bot. Each mid-game restart can still cost a
game on time, so deploys should wait for a quiet moment.

**2. There are no horrendous moves; the huge eval swings are dead-lost endgames.** All 103 played
games were scored with Stockfish 19 (`experiments/match-tools/sf_audit.py`, 60k nodes per position,
both before and after every Trident move; raw rows in `audit-sf19.jsonl`).

- **6,198 Trident moves scored.** ACPL mean 19 cp, median 1 cp. 84 moves lost >= 1.5 pawns at the
  60k-node reference, 54 of which were in positions already worse than -6.00, where every legal move
  loses and Stockfish's own eval swings from -13 to -90 on consecutive moves.
- Removing rows where the "best" move was the move actually played (search instability, not a
  choice) leaves **61** moves >= 1.5 pawns. Only **13** were played from a position better than
  -1.50, and a 1M-node re-check of those 13 clears most of them.
- **No material hangs and no allowed mates from a playable position** in the whole sample. The
  largest genuine loss from a position better than -2.00 is one move, 3.5 pawns.

The 1M-node verification of the 13 candidates (60k figure in brackets):

| game | TC | move | best | loss at 1M | note |
|---|---|---|---|---|---|
| hRNqbhXz vs coda_bot | 60+0 | 20... Rd8 | Nh3+ | **3.48** (3.05) | the worst real error in 103 games |
| GLVaMUtP vs MrTonnerre | 300+3 | 46. Nc3 | Qh3+ | **2.53** (1.57) | 0.00 → -2.53 |
| WU9QlUng vs StockDory | 300+3 | 14... d3 | Ba6 | **2.19** (2.12) | opening slip |
| CIAlUQtG vs coda_bot | 60+0 | 21... Kxd7 | Qxd7 | **2.15** (1.90) | recapture with the wrong piece |
| ifqPIGQV vs StockDory | 120+1 | 25. dxe5 | Bxf4 | 0.73 (2.46) | fine at depth |
| 1JndqtrT vs MrTonnerre | 300+0 | 18. Ne2 | O-O-O | 0.41 (2.80) | fine at depth |
| 7kGBY3G2 vs Vektr64 | 180+2 | 62... Rd2 | Rc2 | **0.00** (8.47) | 60k eval noise, still +11 |
| rgvZzC1U vs kolmato | 180+0 | 55. Rxb7, 56. Rf7 | same | **0.00** (2.87/1.80) | already +15, both fine |
| VE5TbBig vs markthegamer108 | 1200+0 | 13... Bxf5+, 14... Rxe1 | same | **0.00** (2.77/2.45) | mate found next move |

So the "horrible move" impression comes from watching Trident shuffle in endgames it has already
lost, not from it throwing away good positions. Its midgame is objectively sound; the gap is that
the 2900+ bots convert small advantages and Trident does not hold the resulting endings.

The two games finished just after the first pass confirm the pattern: the 10+5 draw against
MrTonnerre (2689) that the bot played at d19–21 with three games capped had **ACPL 4, zero moves
>= 1.5 pawns**; the 5+1 chess960 loss to grail-bot had ACPL 20 and also no move >= 1.5 pawns.

For comparison, the earlier pass with our own net as the reference (`blunder_audit.py`, 12k nodes)
had flagged 22 drops >= 1.2 pawns in 8 games; almost all of those are the same dead-lost-endgame
noise (mate scores and ±90-pawn evals), which is why the stronger reference matters.

**3. Losses are a gradual strength gap, not one bad move.** 42 of the losses had Trident within 1.5
pawns at some point after move 30; the eval then declined over the next 20–40 moves. Only one game
contains a >= 4-pawn drop from a position better than -2.00 (hRNqbhXz). By opponent rating: 100%
below 2000, 62% at 2000–2400, 50% at 2400–2700, 42% at 2700–2900, **20% at 2900–3200 over 55 games**;
White 43%, Black 30%. Trident-bot is 2801 bullet / 2645 blitz / 2676 rapid, so most of the sample is
it playing 250–300 Elo up.

**4. Load costs real depth.** With five live games on 2 vCPU (5 engines x 1 thread) the logs showed
d8–d16 and 8 s moves; with 2–3 games the same positions reach d17–d19 in 5–6 s. The server cannot
feed five searches at once.

**5. Outgoing challenges were 100% broken.** Lichess now rejects `POST /api/challenge/<user>` unless
the request sends `Accept: application/json`, even with `keepAliveStream=true` (the response is still
NDJSON). The bot sent `Accept: application/x-ndjson`, so every challenge failed with HTTP 406 — 97 of
them in the 24 h to 2026-12-06 20:04. No bot game was being started by Trident; only inbound and
open challenges produced games. Fixed in `trident_bot/lichess.py`; the endpoint now answers 429
(rate limit) instead of 406. The failed attempts also spent the account's challenge budget (Lichess
allows 200 credits/day at the bot-vs-bot cost of 1, humans cost 5): 206 attempts in 24 h (176 bots +
30 queued humans = 326 credits), so challenges stay 429-limited until the rolling day frees credits.
A 429 now pauses all challenges for 5 minutes (or the `ratelimit.seconds` the server returns) instead
of hammering the next bot, and a queued human keeps their place.

**6. Time forfeits are mostly restarts and fast controls.** Of the 9 time forfeits, 4 were Trident
losing on time (30+0 after 183 moves, 60+2 after 98, 600+0 after only 53, 5+3 after 116) and 5 were
opponents flagging. The 53-move 600+0 loss and the 5+3 game overlap deploy restarts; losing a 10+0
game after 53 moves is not a clock-allocation failure.

## The garbage moves, precisely (the 50 newest games)

A second pass over the games logged after the first snapshot (2026-12-06 20:10 … 2026-12-07 11:11,
50 games, `sf_audit.py --games 50` at 60k nodes, then the survivors re-checked at 1M nodes) gives a
clean answer to "why does it sometimes play a garbage move":

- 63 % of Trident moves in the sample lose < 1.5 pawns. 12.8 % of moves are searched at depth < 15.
- **Four** moves in those 50 games lose >= 1.5 pawns from a position better than -2.00 at 1M nodes.
  All four are single-move search errors, verified against the engine's own log line:

| game | TC | move | best | loss (1M) | engine's own eval/depth |
|---|---|---|---|---|---|
| g1p5U2ng vs Casanchess-NNUE | 600+5 | 61... fxe4 | Qd6 | **5.40** | -1.67, **d19**, 8.3 s |
| BkvIWXa1 vs chisel-98 | 120+1 | 11... Bxh2+ | h6 | **3.62** | +0.05, **d13**, 2.9 s |
| R7HhKVoG vs Sloth_Engine | 120+2 | 29. Rh3 | Rf3 | **3.64** | +2.51, **d12**, 3.2 s |
| 2sf74I4O vs MrTonnerre | 300+3 | 55. Re1 | a7+ | **2.34** | -2.40, d18, 4.7 s |

So "garbage moves" are **one move every ~12 games**, and they are not a bug: three of the four are
shallow-search blunders in fast controls (d12–d13) and the worst one is the net misevaluating the
resulting position by ~4 pawns at d19 even in a slow game. Nothing hangs a piece or misses a mate
from a healthy position.

Two shuffling "draws" (`AdBxAllD`, `KC78zCsE`) looked like garbage but are correct: Stockfish rates
the positions 0.00 at 1M nodes and Trident is holding a genuinely drawn rook ending (in `KC78zCsE`
it was even the slightly worse side, +1.5 for the opponent, and drew).

The causes are therefore the two levers below, not move generation.

## Changes made

- Bot-vs-bot games capped at 3 (`TRIDENT_BOT_GAMES_MAX=3`), humans still fill to 5, `min_games`
  floor overrides the cap: 3 deep engines instead of 5 starved ones.
- Challenge `Accept` header fixed; 429 backoff added for random, queued and open challenges.
- Queued humans are not dropped when a re-challenge is rate limited.

No engine, net or training change was made. The v4 A/B has since finished and screened: the threats
branch is alive (mean |eval change| 4.15 cp vs its control, 6.61 cp vs Gen 5) but **does not beat the
deployed net** — 300 fixed-node games, v4-b vs Gen 5, gave **−9 Elo (−40…+21)**, and the earlier
60-game +17 was noise. So v4 is not a promotion; the net is not the fix for the occasional blunder.
The remaining levers are CPU (2 vCPU for 3–5 single-threaded engines), lower concurrency, or
endgame time management.

## What the "2 vCPU" box actually is

`shroombrew-oci` is a **`VM.Standard.E2.1.Micro`** — the OCI always-free micro, which is **1/8 of
an OCPU** (burstable) and **1 GB RAM**, not two real cores. With 3–5 searches running it is
saturated at load ~1.3, so each search gets a fraction of an eighth of a core; that is the direct
cause of the d12–d13 fast-control blunders. The free-tier fix is an **Ampere A1.Flex** instance
(always-free A1 quota: 4 OCPU / 24 GB per tenancy, this tenancy currently allows 2 OCPU / 12 GB in
`free-a1-vcn`). The engine is portable to ARM (AVX2 is optional with a scalar fallback), so it can
be rebuilt with `make` on the A1. Capacity is the only obstacle (`Out of host capacity` is common
in eu-frankfurt); the migration is prepared to run the moment a host is available.

## Time management change (2026-12-07)

`allocate_time` now spends ~40 % more per move when there is an increment, and more again in the
endgame, where a single king-and-pawn decision decides the game:

- increment games: budget spread over ~32 own moves instead of 45 (clock refills);
- endgame (material ≤ 13): ~26 moves with an increment, ~39 without;
- no-increment games keep the old conservative spread, because there is no refill;
- hard cap tightened from `remaining * 0.5` to `remaining * 0.25` per move.

A worst-case simulation (engine consumes the full budget, plus 0.35 s/move of handshake overhead)
confirms no time forfeit over 160 own moves for every increment control `30+1` … `600+5`. The
unit tests cover the endgame bonus and the long-game safety property (70/70 pass). This is a
depth lever, not a cure: on the micro the extra seconds are still divided between searches, which
is why the A1 migration matters more.

## Restart safety (2026-12-07)

`check_in` used to rejoin an ongoing game only when it was already Trident's turn, and the first
check-in ran 20 s after startup. A deploy or crash during the opponent's move could therefore leave
a fast game unattended. It now rejoins **every live game** on startup (the session simply waits for
the opponent and answers the instant the turn arrives) and runs the first check-in after 2 s.
Correspondence games are still only joined on our turn, so no engine is held for days. This makes
the A1 migration non-destructive: the old and new hosts can be swapped without forfeiting a game.

Verified live on 2026-12-07: a restart rejoined game `yKxcQx6z` immediately and continued playing.

## Engine speed: exact AVX2 for full-range output weights (2026-12-08)

The Gen 5 net's output weights do not all fit in ±127, so `simd_safe` is false and every evaluation
fell back to the scalar SCReLU loop even on AVX2-capable CPUs. `nnue.cpp` now has
`evaluate_avx2_wide`, an exact AVX2 path for full-range weights: each `x*w*x` term is < 2^31 so it
is exact in 32 bits, and terms are widened to 64 bits before summing. It is bit-identical to
`evaluate_scalar` (verified by `nnuecheck`: 327,802 moves, all match) and the search tree is
identical (`bench 13` = 1,308,697 nodes on both).

Measured nps:

| host | scalar `trident-compat` | exact AVX2 `trident-wide` | gain |
|---|---:|---:|---:|
| OCI micro, EPYC 7551, 1/8 OCPU | 129,028 | 255,642 | **+98%** |
| local i5-1235U | 200,018 | 249,969 | +25% |

Deployed to `shroombrew-oci` on 2026-12-07 20:11 (scalar binary kept as `trident-compat.bak-scalar`).
Live effect over 2,074 moves after the swap versus 3,179 before:

| | before | after |
|---|---:|---:|
| mean depth | 18.91 | **20.62** |
| shared d>=20 | 28% | **41%** |
| mean seconds/move | 4.88 | 4.39 |

So +1.7 ply at slightly less time per move. This is the largest free strength gain found so far and
it directly attacks the depth-limited tactical errors below.

## Second audit: 80 newest games at 200k nodes (2026-12-08)

`sf_audit.py`, 200k nodes, 80 most recent standard games (52 scored so far when this was written).
ACPL deciles: 2, 3.4, 7, 10, 12, 18, 25, 40, 56 — most games are clean; the losses are one tactical
slip each, in sharp middlegames, not long endgame declines.

- Ignoring positions already worse than about -6 (every move loses there) and rows where Stockfish
  agrees the played move was best, the costly errors are middlegame tactics from roughly balanced
  positions: e.g. `8rj0mVNg` 180+2 27.Rxh7+ (?), `K0yjvlZ0` 600+0 77...Rc7, `XlM1UyHx` 180+2
  61...Qe4+.
- Blunder rate is highest in fast increment games (60+2 endgame 13%, 120+1 endgame 9%), consistent
  with too little depth, not with a broken evaluator.
- Conclusion: the ceiling is depth and the net. Depth is what the AVX2 path and (if it ever
  provisions) the A1 host buy. There is no cheap single-move bug left to fix.

### Candidate: LowMaterialGuard (rejected)

`LowMaterialGuard=true` skips the move-loop pruning (LMP, futility, history, SEE) when the side to
move has only king and pawns, so K+P endings are searched without shortcuts. It was queued in the
older audit and never matched. Tested 2026-12-08: 139 fixed-node pairs at 100k nodes/move, Gen 5
net, UHO-8mvs, both sides the same binary. Result **−13.4 Elo (95% −40.2..+13.3)**, pentanomial
`[5, 35, 62, 21, 7]`. Not promoted. This agrees with the audit: the decisive errors are middlegame
tactics, not K+P conversions.

### Gambit mode is strength-neutral (kept on for style)

The operator wants Trident's aggressive gambit style on. Two fixed-node matches checked whether that
costs strength. First, 60 pairs at 100k nodes: **−2.9 Elo (95% CI includes 0)**. Second, 320 pairs at
100k nodes, `Gambits=true` + `GambitBook=gambits-cc0.book` versus `Gambits=false`, both sides the same
`trident-wide` binary, Gen 5 net, UHO-8mvs: **+11.9 Elo (95% −5.8..+29.8)**, pentanomial
`[14, 74, 121, 98, 13]`, 640 games, no illegal or forfeit. Mean depth was 14.70 (cand) vs 14.72
(base), so the book does not distort the search. Verdict: **no measurable cost; gambits stay on.**

### Candidate: NMPMinMaterial (rejected)

`NMPMinMaterial=600` skips null-move pruning when the side to move has less than 600 non-pawn
material, meant to help zugzwang-heavy endings convert. Tested 2026-12-08: 300 fixed-node pairs at
100k nodes/move. Result **−11.6 Elo (95% −29.7..+6.5)**, pentanomial `[13, 87, 118, 71, 11]`, 600
games, no illegal or forfeit. The cause shows in the node data: mean depth **13.75 (cand) vs 14.64
(base)** — losing null move in more positions costs ~0.9 ply, which is the wrong trade for a
depth-limited tactical engine. With `LowMaterialGuard` also rejected, the endgame-pruning queue is
empty: the decisive errors are middlegame tactics, not endgame technique.

### Candidate: LMRScale=150 (rejected)

Late-move reduction was only ever tested at fixed depth before, which penalises any more aggressive
setting by construction. Retested 2026-12-08 at fixed **nodes**: 300 pairs, result **−6.9 Elo (95%
−24.1..+10.2)**, pentanomial `[13, 73, 135, 71, 8]`, 600 games, no illegal or forfeit. It did reach
**+1.1 ply deeper** (15.88 vs 14.76) for the same nodes, yet scored slightly worse: the deeper but
more aggressively reduced tree misses exactly the sharp tactics the losses come from. Neutral at best,
not promoted. All cheap search knobs are now measured; the engine is at its current-net ceiling.

### Candidate: Contempt (draw avoidance)

44% of Trident's games are draws, and every draw in the 2026-12-08 sample ended at engine eval 0 by
*choosing* repetition (e.g. shuffling Re7/Re8 at depth 32), many against 2600–2800 bots Trident can
out-play. A small contempt tells the root side that a repetition/50-move draw is worth slightly less
than 0, so it plays on for a win instead of shuffling.

Implementation (`search.cpp`): a new `Contempt` UCI option (spin, default 0, range −100..100) replaces
the `return 0` at the repetition and 50-move draw sites with
`pos.stm == root_stm ? -contempt : +contempt` (insufficient-material draws stay exactly 0). With
`Contempt=0` the bench is bit-identical to the deployed build (`bench 12`: 643,392 nodes), so the
default changes nothing. Test: fixed-node self-play, `Contempt=0` vs `Contempt=25`, 100k nodes,
UHO-8mvs. Self-play is the pessimistic test — it measures whether pressing costs games against equal
opposition; gains against weaker opponents would be higher.

Result (2026-12-08): 300 pairs / 600 games, no illegal or forfeit, **−0.6 Elo (95% −18.6..+17.4)** —
a wash, exactly as theory predicts for equal opposition (pressing splits converted draws into evens
wins/losses). Contempt is confirmed *active*: at `Contempt=100` the bench changes (KQ-vs-K +1875→+1556,
a KP ending +294→+280) and the node count moves, all in draw-reachable endings. Because self-play
cannot measure the vs-weaker gain, it is deployed **rating-gated** (`contempt_for_rating`): full below
2600, 2/3 at 2600–2750, 1/3 at 2750–2900, **0 at 2900+** where Trident is the underdog. The live
draw rate and score in the 2600–2800 band are the real validation.

## Reproduce

```
# full sample, Stockfish 19, 60k nodes per position (about 45 min on 3 workers)
python experiments/match-tools/sf_audit.py experiments/lichess-strength-audit/games-2026-12-06.pgn \
  --nodes 60000 --workers 3 --min-loss 150 \
  --out experiments/lichess-strength-audit/audit-sf19.jsonl
python experiments/match-tools/audit_summary.py experiments/lichess-strength-audit/audit-sf19.jsonl

# cheaper first pass with our own net as the reference
python experiments/match-tools/blunder_audit.py games.pgn --nodes 12000 --games 8
```

`games-2026-12-06.pgn` is the snapshot the numbers above refer to (101 played games + 3 abandons).
`blunder_audit.py` skips chess960 (our engine has no `UCI_Chess960`); `sf_audit.py` includes it.
