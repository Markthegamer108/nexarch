# Gen 5 vs full-strength Stockfish 19 at 10+0.1, concurrency 4

Same protocol as `../anchor-gen4-vs-sf19-c4/` so the two are directly comparable: same binary
(`engine/nexarch-netpromo`, sha256 `82e2db45…`, identical search to the Gen 4 anchor's), same UHO-8mvs openings,
seed 20261216, 40 fixed pairs, concurrency 4, Stockfish 19 at defaults with its own network, `Gambits=false`.
Only the network differs: `nets/trident-g5.nnue` (sha256 `47f66c85…`).

| | Gen 4 | Gen 5 |
|---|---|---|
| Elo vs SF19 (95%) | −284.9 (−337.2..−241.4) | **−240.8 (−292.2..−197.3)** |
| pentanomial | `[14,26,0,0,0]` | `[11,26,3,0,0]` |
| mean depth (Trident / SF19) | 16.51 / 19.42 | 16.77 / 19.35 |
| mean nodes per move (Trident / SF19) | 314,791 / 204,645 | 291,298 / 190,118 |
| time forfeits | 0 / 0 | 0 / 0 |

Gen 5 closes the gap by about 44 Elo on identical openings, consistent with its +25..+55 gain over Gen 4.
It scored three half-point pairs against Stockfish 19 where Gen 4 scored none. The remaining gap is about
240 Elo.
