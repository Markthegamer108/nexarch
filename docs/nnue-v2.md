# NXNN v2: king-bucketed inputs and material output buckets

NXNN v2 widens the network's input layer without making each move more expensive to update. Each side's 768 piece
features are replicated into *input buckets*, and the side's own king square selects the bucket. Optionally the board
is mirrored so that king is always on files a-d. The output layer is replicated into *output buckets*, and the number
of pieces on the board selects one. A move still adds and removes the same 2-4 feature rows as in v1. Only when a
king crosses into another bucket, or across the mirror line, is that side's half of the accumulator rebuilt, and a
refresh cache makes that rebuild cheap.

The engine loads both formats. A v1 file behaves exactly as before: 1 input bucket, no mirroring, 1 output bucket.

## Network

```
inputs (per side)  input_buckets x 768 sparse features
accumulator        (inputs -> H) x 2 sides, shared weights, i16, QA = 255
activation         SCReLU: clamp(x, 0, QA)^2
output             Linear(2H -> 1) per output bucket, QB = 64; the side to move's half comes first
eval (cp)          ((sum / QA) + out_bias[b]) * 400 / (QA * QB), integer division truncating toward zero
```

## Features

For a perspective `p` (White = 0, Black = 1), let `k` be `p`'s own king square (a1 = 0, b1 = 1, ..., h8 = 63):

```
flip   = mirror and file(k) >= 4                    # e-h
x      = (56 if p == Black else 0) ^ (7 if flip else 0)
bucket = layout[k ^ x]
index  = bucket * 768 + side * 384 + piece_type * 64 + (square ^ x)
```

- `side` is 0 for `p`'s own pieces and 1 for the opponent's.
- `piece_type` runs pawn = 0 ... king = 5.
- XOR with 56 flips the ranks for Black, as in v1. XOR with 7 flips the files when mirroring is on.

With 1 input bucket and no mirroring, this is exactly the v1 feature.

Default 16-bucket layout, seen from the perspective's own side. Files e-h mirror files a-d. With mirroring on,
only the a-d half is ever looked up:

```
ranks 5-8   14 14 15 15 | 15 15 14 14
rank 4      12 12 13 13 | 13 13 12 12
rank 3       8  9 10 11 | 11 10  9  8
rank 2       4  5  6  7 |  7  6  5  4
rank 1       0  1  2  3 |  3  2  1  0
             a  b  c  d    e  f  g  h
```

Output bucket: `min((popcount(all pieces) - 2) / 4, 7)` for 8 output buckets, and 0 for 1. Two kings give bucket 0;
30-32 pieces give bucket 7.

## File format

Little-endian, no padding:

| field | type | notes |
|---|---|---|
| magic | `char[4]` | `NXNN` |
| version | `u32` | 2 |
| hidden | `u32` | H, a multiple of 16, at most 4096 |
| input_buckets | `u32` | 1-32 (the trainer writes 1 or 16) |
| output_buckets | `u32` | 1 or 8 |
| flags | `u32` | bit 0 = mirror; every other bit must be 0 |
| layout | `u8[64]` | input bucket of each oriented king square, each `< input_buckets` |
| ft_weights | `i16[input_buckets * 768][H]` | feature-major: the H weights of feature 0, then feature 1, ... |
| ft_bias | `i16[H]` | |
| out_weights | `i16[output_buckets][2H]` | each within +-127; the side to move's H weights come first |
| out_bias | `i32[output_buckets]` | |

The engine rejects files whose size does not match the header.

For comparison, v1 is `NXNN`, `u32 1`, `u32 H`, `u32 0`, `i16 ft_weights[768][H]`, `i16 ft_bias[H]`,
`i16 out_weights[2H]`, `i32 out_bias`.

Sizes: H = 1024 with 16 input buckets and 8 output buckets is 25.2 MB, and H = 4096 is 100.8 MB.

## Engine

- `nnue::Network::load` reads v1 and v2 and precomputes `king_state[side][king square] = bucket * 2 + flip`.
- Each half of an `Accumulator` records the king state it was computed for. After a move, `nnue::update` updates a
  half incrementally when its king state is unchanged. Otherwise it refreshes that half alone.
- The refresh goes through `nnue::RefreshCache`, one per search thread. The cache keeps an accumulator and the piece
  bitboards it represents for every side × input bucket × flip state. A refresh applies only the pieces that differ
  from the cached position, then copies the result. In `bench 13` about 5% of accumulator halves are refreshed, at
  about 6 feature rows each instead of about 30.
- The output bucket is chosen at evaluation time. The AVX2 output layer (the mullo/madd trick) runs per bucket and
  needs every output weight within +-127.
- `nnuecheck [games]` plays random games and checks every move against a full recomputation. At every ply it also
  checks all legal king moves, castlings, en passant captures and promotions, which exercises the cache with sibling
  positions the way the search does. It counts king-bucket changes and mirror flips.
- Debug build: compiling with `-DNNUE_VERIFY` recomputes the accumulator from scratch at every search evaluation and
  aborts on any difference.

## Trainer

```
--input-buckets {1,16}   --mirror   --output-buckets {1,8}
--init-from V1.pt        warm start: every input bucket gets a copy of the v1 feature weights, every output bucket
                         a copy of the v1 output layer (a v2 checkpoint of the same shape is loaded as it is)
--init-flip              with --mirror: copy the v1 weights mirrored left-right instead (see below)
```

With 1/1 buckets and no `--mirror`, everything is the v1 trainer: the same checkpoints, the same export bytes and the
same output (`tests/test_total_steps.py` compares it with the baseline trainer).

v2 checkpoints carry two extra buffers, `nnue_config = [2, input_buckets, output_buckets, flags]` and `nnue_layout`.
`tools/export_net.py`, `tools/widen.py` and `tools/eval_net.py` read the configuration from them. `--resume` refuses a
checkpoint whose shape does not match the options.

Warm starts:
- Without mirroring, the copy computes exactly the v1 function. Gen 4 copied into 16 buckets plus 8 output buckets
  reproduces Gen 4's bench node counts.
- With mirroring, a side whose king is on files e-h sees its features flipped left-right, which the v1 weights were
  never trained on. On 1,010 opening and game positions, the plain copy of Gen 4 differs from Gen 4 by 64 cp on
  average, and by more than 20 cp in 76% of positions.
- `--init-flip` copies the left-right mirrored v1 weights instead. That makes the warm start exact whenever both kings
  are on files e-h (all 887 such positions in that set; 888 of 1,010 identical overall), with a mean difference
  of 11 cp and 9.9% of positions more than 20 cp away.

Widening (`tools/widen.py`) gives new neurons small random input weights in every bucket and zero output weights in
every output bucket, so the widened network evaluates exactly as before.

## Tools

- `tools/nnue_convert.py`: turns a v1 network into v2 buckets. From a `.pt` it runs the trainer's warm start; from a
  `.nnue` it copies the integer weights and can zero-pad to a wider H.
- `tools/nnue_parity.py`: checks that the trainer's integer evaluation equals the engine's `eval` on positions from
  datagen records and FEN/EPD files, that the training decoder gives the same features as the reference feature
  code, and that the exported file equals `quantize(checkpoint)`. `--against` compares two networks in the engine.
- `tests/test_nnue_v2.py`: decoder vs feature parity in every configuration, warm-start and widening invariants, the
  file round trip, engine vs trainer evaluations and `nnuecheck`, and resume of a bucketed training run.

## Commands

```
# warm start + streaming training (h1024, 16 mirrored input buckets, 8 output buckets; Gen 5 A/B settings)
python trainer/train.py --data 'data/*.bin' --out v2.nnue --hidden 1024 \
    --input-buckets 16 --mirror --output-buckets 8 --init-from nets/nexarch-g4.pt --init-flip \
    --batch 8192 --lr 0.0002 --wdl 0.4 --stream 16000000 --total-steps 750000 --save-steps 4000

# widen an h1024 v2 checkpoint to h4096 (for train.py --init-from / --resume)
python tools/widen.py --from v2.pt --hidden 4096 --out v2-h4096.pt --nnue v2-h4096.nnue

# check a network
printf 'setoption name EvalFile value v2.nnue\nnnuecheck\n' | engine/trident
python tools/nnue_parity.py --engine engine/trident --nnue v2.nnue --pt v2.pt --data sample.bin \
    --fens openings/uho-8mvs.epd --fens-count 500
```
