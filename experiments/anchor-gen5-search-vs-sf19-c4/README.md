# Gen 5 + promoted search vs full-strength Stockfish 19 at 10+0.1, concurrency 4

Same protocol as `../anchor-gen4-vs-sf19-c4/` and `../anchor-gen5-vs-sf19-c4/`: UHO-8mvs openings, seed
20261216, 40 fixed pairs, concurrency 4, Stockfish 19 at defaults with its own network, `Gambits=false`,
nothing else running. Binary `engine/trident-anchor-b` (sha256 `92232ff1…`), a pinned copy of the release
build with the promoted search defaults (`CheckExtension=false`, `TtPvSign=-1`); network
`nets/trident-g5.nnue`; `bench 12` = 643,392 nodes.

| engine | Elo vs SF19 (95%) | pentanomial | depth (Trident / SF19) |
|---|---|---|---|
| Gen 4 | −284.9 (−337.2..−241.4) | `[14,26,0,0,0]` | 16.51 / 19.42 |
| Gen 5 | −240.8 (−292.2..−197.3) | `[11,26,3,0,0]` | 16.77 / 19.35 |
| **Gen 5 + search** | **−221.1 (−280.1..−171.7)** | `[12,21,7,0,0]` | 17.26 / 20.98 |

Zero time forfeits on either side. Mean ms/move 248.7 (Trident) vs 252.2 (SF19).

Each anchor has about ±50 Elo of uncertainty, so the steps are not individually resolved here; the two
gains were measured directly in their own SPRTs (+56.8 and +33.1, both early-stopped). Over the day the
gap to full-strength Stockfish 19 moved from about −285 to about −221 on identical openings, and Trident
went from 0 to 7 half-point pairs.
