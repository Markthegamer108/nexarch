#!/usr/bin/env python3
import argparse
import json
import concurrent.futures
import glob
import math
import os
import struct
import time

import numpy as np
import torch
import torch.nn as nn

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
assert RECORD.itemsize == 32
QA, QB, SCALE = 255, 64, 400
PAD = 768
CHECK_FENS = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R2QK2R w KQ - 0 8",
    "2r3k1/pp3ppp/4p3/3pP3/3P4/P1R2N2/1q3PPP/3Q2K1 b - - 0 1",
    "8/8/8/4k3/8/8/3QK3/8 w - - 0 1",
]


def sane(rec):
    occ = np.ascontiguousarray(rec["occ"]).view(np.uint8).reshape(len(rec), 8)
    ok = np.unpackbits(occ, axis=1).sum(1) <= 32
    if not ok.all():
        print(f"dropped {int((~ok).sum()):,} impossible records (more than 32 pieces)", flush=True)
        return rec[ok]
    return rec


def load_records(patterns, max_positions=0):
    files = sorted({f for p in patterns for f in glob.glob(p, recursive=True)})
    if not files:
        raise SystemExit(f"no data files match {patterns}")
    data = sane(np.concatenate([np.fromfile(f, dtype=RECORD) for f in files]))
    print(f"loaded {len(data):,} positions from {len(files)} file(s)", flush=True)
    if max_positions and len(data) > max_positions:
        data = data[np.random.default_rng(0).permutation(len(data))[:max_positions]]
    return data


def decode(rec, chunk=500_000):
    n = len(rec)
    us = np.full((n, 32), PAD, np.int16)
    them = np.full((n, 32), PAD, np.int16)
    for start in range(0, n, chunk):
        r = rec[start:start + chunk]
        m = len(r)
        occ = np.ascontiguousarray(r["occ"]).view(np.uint8).reshape(m, 8)
        bits = np.unpackbits(occ, axis=1, bitorder="little").astype(bool)
        nibbles = np.empty((m, 32), np.uint8)
        nibbles[:, 0::2] = r["pcs"] & 15
        nibbles[:, 1::2] = r["pcs"] >> 4
        slot = np.cumsum(bits, axis=1, dtype=np.int16) - 1
        rows, squares = np.nonzero(bits)
        slots = slot[rows, squares]
        codes = nibbles[rows, slots].astype(np.int16)
        color, ptype = codes // 6, codes % 6
        stm = r["stm"][rows].astype(np.int16)
        squares = squares.astype(np.int16)

        def feature(persp):
            relative = (color != persp).astype(np.int16) * 384
            return relative + ptype * 64 + np.where(persp == 0, squares, squares ^ 56)

        us[start + rows, slots] = feature(stm)
        them[start + rows, slots] = feature(1 - stm)
    return us, them


def targets(rec, wdl):
    stm = rec["stm"].astype(np.float32)
    score = rec["score"].astype(np.float32) * (1 - 2 * stm)
    result = rec["result"].astype(np.float32) / 2
    result = np.where(stm == 0, result, 1 - result)
    w = np.where(rec["spare"] & 1, np.float32(0), np.float32(wdl))
    return (w * result + (1 - w) / (1 + np.exp(-score / SCALE))).astype(np.float32)


class NNUE(nn.Module):
    def __init__(self, hidden):
        super().__init__()
        self.hidden = hidden
        self.ft = nn.EmbeddingBag(PAD + 1, hidden, mode="sum", padding_idx=PAD)
        self.ft_bias = nn.Parameter(torch.zeros(hidden))
        self.out = nn.Linear(2 * hidden, 1)
        with torch.no_grad():
            self.ft.weight.normal_(0.0, 0.05)
            self.ft.weight[PAD].zero_()

    def forward(self, us, them):
        a = (self.ft(us) + self.ft_bias).clamp(0, 1).square()
        b = (self.ft(them) + self.ft_bias).clamp(0, 1).square()
        return self.out(torch.cat([a, b], dim=1)).squeeze(1)

    def clip(self):
        with torch.no_grad():
            self.ft.weight.clamp_(-1.98, 1.98)
            self.out.weight.clamp_(-1.98, 1.98)


def quantize(model):
    ft_w = model.ft.weight.detach().cpu().double()[:768]
    q = lambda t, s: torch.round(t * s).clamp(-32767, 32767).to(torch.int16).numpy()
    return (q(ft_w, QA), q(model.ft_bias.detach().cpu().double(), QA),
            q(model.out.weight.detach().cpu().double()[0], QB),
            int(round(float(model.out.bias.detach().cpu()[0]) * QA * QB)))


def export(model, path):
    ft_w, ft_b, out_w, out_b = quantize(model)
    with open(path, "wb") as f:
        f.write(b"NXNN")
        f.write(struct.pack("<III", 1, model.hidden, 0))
        for arr in (ft_w, ft_b, out_w):
            f.write(arr.astype("<i2").tobytes())
        f.write(struct.pack("<i", out_b))
    print(f"wrote {path} (hidden {model.hidden})", flush=True)


def trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def fen_features(fen):
    placement, side = fen.split()[:2]
    stm = 0 if side == "w" else 1
    us, them, rank, file = [], [], 7, 0
    for ch in placement:
        if ch == "/":
            rank, file = rank - 1, 0
        elif ch.isdigit():
            file += int(ch)
        else:
            code = "PNBRQKpnbrqk".index(ch)
            color, ptype, sq = code // 6, code % 6, rank * 8 + file
            feat = lambda p: (0 if color == p else 384) + ptype * 64 + (sq if p == 0 else sq ^ 56)
            us.append(feat(stm))
            them.append(feat(1 - stm))
            file += 1
    return us, them


def quantized_eval(q, fen):
    ft_w, ft_b, out_w, out_b = (a.astype(np.int64) if isinstance(a, np.ndarray) else a for a in q)
    h = len(ft_b)
    us, them = fen_features(fen)
    x = np.clip(ft_b + ft_w[us].sum(0), 0, QA)
    y = np.clip(ft_b + ft_w[them].sum(0), 0, QA)
    total = int((x * x * out_w[:h]).sum() + (y * y * out_w[h:]).sum())
    return trunc_div((trunc_div(total, QA) + out_b) * SCALE, QA * QB)


def main_stream(args, dev):
    files = sorted({f for p in args.data for f in glob.glob(p, recursive=True)})
    if not files:
        raise SystemExit(f"no data files match {args.data}")
    maps = [np.memmap(f, dtype=RECORD, mode="r") for f in files]
    n = sum(len(m) for m in maps)
    block = int(max(1024, min(65536, n // 1000)))
    blocks = [(i, s, min(len(m), s + block)) for i, m in enumerate(maps) for s in range(0, len(m), block)]
    rng = np.random.default_rng(1)
    order = rng.permutation(len(blocks))
    n_val_blocks = max(1, min(len(blocks) // 50, -(-200_000 // block)))
    val_blocks = [blocks[i] for i in order[:n_val_blocks]]
    train_blocks = [blocks[i] for i in order[n_val_blocks:]]
    if args.max_positions:
        kept, total = [], 0
        for b in train_blocks:
            if total >= args.max_positions:
                break
            kept.append(b)
            total += b[2] - b[1]
        train_blocks = kept
    n_train = sum(e - s for _, s, e in train_blocks)
    per_chunk = max(1, args.stream // block)

    def load(bl):
        rec = sane(np.concatenate([np.asarray(maps[f][s:e]) for f, s, e in bl]))
        us, them = decode(rec)
        return us, them, targets(rec, args.wdl)

    def chunks_of(epoch_blocks):
        return [epoch_blocks[i:i + per_chunk] for i in range(0, len(epoch_blocks), per_chunk)]

    def steps_in(chunks):
        return sum(max(1, sum(e - s for _, s, e in c) // args.batch) for c in chunks)

    to = lambda a: torch.from_numpy(np.ascontiguousarray(a)).to(dev)
    vu, vt, vy = load(val_blocks)
    va = [to(vu), to(vt), to(vy)]
    n_val = len(vy)
    del vu, vt
    print(f"streaming {n:,} positions from {len(files)} file(s): {n_train:,} for training, {n_val:,} for validation, "
          f"blocks of {block:,}, chunks of about {per_chunk * block:,}", flush=True)

    model = NNUE(args.hidden).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.0)
    done = 0
    resume_epoch = 1
    resume_chunk = 0
    resume_intra = 0
    plan = None
    if args.resume:
        state = torch.load(args.resume, map_location=dev)
        model.load_state_dict(state)
        side = os.path.splitext(args.resume)[0] + ".train.pt"
        if os.path.exists(side):
            extra = torch.load(side, map_location=dev, weights_only=False)
            if "opt" in extra and len(extra["opt"]["state"]):
                opt.load_state_dict(extra["opt"])
            if "progress" in extra:
                done = int(extra["progress"].get("step", 0))
                resume_epoch = max(1, int(extra["progress"].get("epoch", 1)))
                resume_chunk = max(0, int(extra["progress"].get("chunk", 0)))
                resume_intra = max(0, int(extra["progress"].get("intra", 0)))
                if "rng" in extra:
                    np.random.set_state(extra["rng"]["numpy"])
                    torch.set_rng_state(extra["rng"]["torch"].cpu())
            plan = extra.get("plan")
            if (plan or {}).get("fixed_steps", 0) != args.total_steps:
                raise SystemExit(f"{side} was saved with --total-steps {(plan or {}).get('fixed_steps', 0)}; "
                                 "resume it with the same value")
            print(f"resumed from {args.resume} at step {done:,} epoch {resume_epoch} chunk {resume_chunk} "
                  f"with optimizer state", flush=True)
        else:
            print(f"resumed from {args.resume} (weights only, no optimizer state)", flush=True)

    def loss_on(u, t, y):
        return (torch.sigmoid(model(u.long(), t.long())) - y).square().mean()

    epoch_order = lambda e: [train_blocks[i] for i in np.random.default_rng(1000 + e).permutation(len(train_blocks))]
    steps_per_epoch = steps_in(chunks_of(epoch_order(1)))
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)

    def chunks_at(e):
        return chunks_of(epoch_order(e))

    probe_chunks = chunks_at(resume_epoch)
    probe_at = min(resume_chunk, max(0, len(probe_chunks) - 1))
    first = pool.submit(load, probe_chunks[probe_at]) if probe_chunks else None

    step_limit = None
    if args.total_steps:
        need, epochs = 0, 0
        while need < args.total_steps:
            epochs += 1
            got = steps_in(chunks_at(epochs))
            if not got:
                raise SystemExit("no training positions for --total-steps")
            need += got
        args.epochs = epochs
        step_limit = args.total_steps
        print(f"fixed plan: {args.total_steps:,} steps over {epochs} epoch(s)", flush=True)
    if args.time_budget:
        model.train()
        cu, ct, cy = first.result()
        tr = [to(cu[:args.batch * 24]), to(ct[:args.batch * 24]), to(cy[:args.batch * 24])]
        def seconds_per_step(k, off):
            t0 = time.time()
            for i in range(k):
                j = ((off + i) * args.batch) % max(1, len(tr[2]) - args.batch + 1)
                opt.zero_grad(set_to_none=True)
                loss_on(tr[0][j:j + args.batch], tr[1][j:j + args.batch], tr[2][j:j + args.batch]).backward()
            if dev.type == "cuda":
                torch.cuda.synchronize()
            return (time.time() - t0) / k
        seconds_per_step(3, 0)
        per_step = seconds_per_step(20, 3) * 1.1
        opt.zero_grad(set_to_none=True)
        del tr
        planned = int(args.time_budget * 60 / per_step)
        step_limit = max(1, min(steps_per_epoch * args.epochs, planned))
        full_epochs = step_limit // steps_per_epoch
        args.epochs = max(1, -(-step_limit // steps_per_epoch))
        print(f"time budget {args.time_budget:.0f} min, {per_step * 1000:.0f} ms per step: "
              f"{step_limit:,} steps, {full_epochs} full epoch(s) and {step_limit - full_epochs * steps_per_epoch:,} more",
              flush=True)

    total_steps = step_limit or steps_per_epoch * args.epochs
    if plan and plan.get("total_steps"):
        total_steps = max(int(plan["total_steps"]), done + 1)
        if step_limit is not None:
            step_limit = min(step_limit, total_steps)
    warmup = min(200, max(1, total_steps // 10 + 1))
    start_step = done

    def lr_factor(s):
        g = start_step + s
        return min(1.0, (g + 1) / warmup) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * min(g, total_steps) / total_steps)))

    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr_factor)
    print(f"training {n_train:,} positions, {args.epochs} epochs x {steps_per_epoch} steps, hidden {args.hidden}, "
          f"plan {total_steps:,} steps from {start_step:,}", flush=True)
    start = time.time()

    def save_atomic(path, obj):
        tmp = path + ".tmp"
        torch.save(obj, tmp)
        os.replace(tmp, path)

    def checkpoint(step, epoch_label, loss_value, chunk, intra, next_epoch):
        base = args.out.rsplit(".", 1)[0]
        save_atomic(base + ".pt", model.state_dict())
        save_atomic(base + ".train.pt", {
            "opt": opt.state_dict(),
            "progress": {"epoch": int(next_epoch), "step": int(step), "chunk": int(chunk), "intra": int(intra),
                         "train_loss": float(loss_value), "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
            "plan": {"total_steps": int(total_steps), "warmup": int(warmup), "epochs": int(args.epochs),
                     "batch": int(args.batch), "lr": float(args.lr), "hidden": int(args.hidden),
                     **({"fixed_steps": int(args.total_steps)} if args.total_steps else {})},
            "rng": {"numpy": np.random.get_state(), "torch": torch.get_rng_state()},
        })
        json.dump({"epoch": int(epoch_label), "step": int(step), "train_loss": float(loss_value),
                   "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
                  open(base + ".state.json", "w"))

    for epoch in range(resume_epoch, args.epochs + 1):
        model.train()
        chunks = chunks_at(epoch)
        if not chunks:
            break
        start_c = resume_chunk if epoch == resume_epoch else 0
        start_c = min(start_c, len(chunks) - 1)
        pending = first if epoch == resume_epoch else pool.submit(load, chunks[0])
        running, steps = 0.0, 0
        stop = False
        stop_at = None
        for c in range(start_c, len(chunks)):
            cu, ct, cy = pending.result()
            if c + 1 < len(chunks):
                pending = pool.submit(load, chunks[c + 1])
            tr = [to(cu), to(ct), to(cy)]
            del cu, ct, cy
            m = len(tr[2])
            gen = torch.Generator(device=dev).manual_seed(1_000_000 + epoch * 10_000 + c)
            perm = torch.randperm(m, device=dev, generator=gen)
            first_i = resume_intra if (epoch == resume_epoch and c == resume_chunk) else 0
            for i in range(first_i, max(1, m // args.batch)):
                if args.stop_after and done >= args.stop_after:
                    stop = True
                    stop_at = (c, i)
                    break
                if step_limit is not None and done >= step_limit:
                    stop = True
                    stop_at = (c, i)
                    break
                if args.time_budget and time.time() - start >= args.time_budget * 60:
                    stop = True
                    stop_at = (c, i)
                    break
                idx = perm[i * args.batch:(i + 1) * args.batch]
                loss = loss_on(tr[0][idx], tr[1][idx], tr[2][idx])
                opt.zero_grad(set_to_none=True)
                loss.backward()
                opt.step()
                model.clip()
                sched.step()
                running += loss.item()
                steps += 1
                done += 1
                if done in args.snapshot_steps:
                    save_atomic(f"{args.out.rsplit('.', 1)[0]}.s{done}.pt", model.state_dict())
                    print(f"snapshot step {done:,}", flush=True)
                if args.save_steps and done % args.save_steps == 0:
                    checkpoint(done, epoch, running / max(1, steps), c, i + 1, epoch)
                    print(f"checkpoint step {done:,} at {time.time() - start:.0f}s", flush=True)
            del tr, perm
            if stop:
                break
        model.eval()
        with torch.no_grad():
            val = sum(loss_on(va[0][j:j + 65536], va[1][j:j + 65536], va[2][j:j + 65536]).item() * len(va[2][j:j + 65536])
                      for j in range(0, n_val, 65536)) / n_val
        print(f"epoch {epoch:3d}  train {running / max(1, steps):.5f}  val {val:.5f}  lr {sched.get_last_lr()[0]:.2e}  "
              f"{time.time() - start:.0f}s", flush=True)
        export(model, args.out)
        if stop_at is not None:
            checkpoint(done, epoch, running / max(1, steps), stop_at[0], stop_at[1], epoch)
        else:
            checkpoint(done, epoch, running / max(1, steps), 0, 0, epoch + 1)
        if stop:
            print(f"training stopped after {done:,} steps", flush=True)
            break
    pool.shutdown()
    if args.total_steps and done < args.total_steps and not args.stop_after:
        raise SystemExit(f"training ended after {done:,} of the {args.total_steps:,} planned steps")
    q = quantize(model)
    with torch.no_grad():
        for fen in CHECK_FENS:
            u, t = fen_features(fen)
            pad = lambda f: torch.tensor([f + [PAD] * (32 - len(f))], device=dev)
            raw = float(model(pad(u), pad(t))[0]) * SCALE
            print(f"check: quantized {quantized_eval(q, fen):6d}  float {raw:8.1f}  {fen}", flush=True)

def step_list(text):
    steps = sorted({int(s) for s in text.split(",") if s.strip()})
    if any(s <= 0 for s in steps):
        raise ValueError(text)
    return steps


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", nargs="+", required=True, help="glob(s) of datagen .bin files")
    p.add_argument("--out", default="nexarch.nnue")
    p.add_argument("--hidden", type=int, default=128)
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--batch", type=int, default=16384)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--wdl", type=float, default=0.5, help="weight of the game result vs the search score")
    p.add_argument("--max-positions", type=int, default=0)
    p.add_argument("--resume", help="continue from a .pt checkpoint")
    p.add_argument("--device", default="auto")
    p.add_argument("--time-budget", type=float, default=0,
                   help="minutes: train fewer epochs if --epochs would not fit (timed on the first steps)")
    p.add_argument("--save-steps", type=int, default=4000,
                   help="write a checkpoint every N steps so a killed job loses at most that much")
    p.add_argument("--stop-after", type=int, default=0, metavar="N",
                   help="stop after N total steps without changing the LR plan (used by the recovery test)")
    p.add_argument("--stream", type=int, default=0, metavar="N",
                   help="train from disk in shuffled chunks of about N positions (for data that does not fit in memory)")
    p.add_argument("--total-steps", type=int, default=0, metavar="N",
                   help="train exactly N steps: the LR schedule spans N steps and training stops at N, whatever the "
                        "data size or --epochs (--stream only; not with --time-budget)")
    p.add_argument("--snapshot-steps", type=step_list, default="", metavar="A,B,...",
                   help="also keep the weights at these steps as OUT.sSTEP.pt, separate from the rolling checkpoint "
                        "(--stream only)")
    args = p.parse_args()
    if args.total_steps < 0:
        p.error("--total-steps must not be negative")
    if args.total_steps and args.time_budget:
        p.error("--total-steps and --time-budget cannot be combined")
    if (args.total_steps or args.snapshot_steps) and not args.stream:
        p.error("--total-steps and --snapshot-steps need --stream")
    if args.total_steps and args.snapshot_steps and args.snapshot_steps[-1] > args.total_steps:
        p.error("--snapshot-steps must not exceed --total-steps")

    torch.manual_seed(0)
    dev = torch.device("cuda" if args.device == "auto" and torch.cuda.is_available() else
                       args.device if args.device != "auto" else "cpu")
    print(f"device: {dev}" + (f" ({torch.cuda.get_device_name(dev)})" if dev.type == "cuda" else ""), flush=True)
    if args.stream:
        return main_stream(args, dev)

    rec = load_records(args.data, args.max_positions)
    t0 = time.time()
    us, them = decode(rec)
    tgt = targets(rec, args.wdl)
    print(f"decoded in {time.time() - t0:.1f}s; mean target {tgt.mean():.3f}", flush=True)

    n = len(rec)
    order = np.random.default_rng(1).permutation(n)
    n_val = min(max(n // 50, 1), 200_000)
    val_idx, train_idx = order[:n_val], order[n_val:]
    to = lambda a: torch.from_numpy(np.ascontiguousarray(a)).to(dev)
    tr = [to(us[train_idx]), to(them[train_idx]), to(tgt[train_idx])]
    va = [to(us[val_idx]), to(them[val_idx]), to(tgt[val_idx])]
    del us, them

    model = NNUE(args.hidden).to(dev)
    if args.resume:
        model.load_state_dict(torch.load(args.resume, map_location=dev))
        print(f"resumed from {args.resume}", flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.0)
    steps_per_epoch = max(1, math.ceil(len(train_idx) / args.batch))

    def loss_on(u, t, y):
        return (torch.sigmoid(model(u.long(), t.long())) - y).square().mean()

    step_limit = None
    if args.time_budget:
        model.train()
        probe = torch.randperm(len(train_idx), device=dev)

        def seconds_per_step(k):
            t = time.time()
            for i in range(k):
                idx = probe[(i * args.batch) % len(train_idx):][:args.batch]
                opt.zero_grad(set_to_none=True)
                loss_on(tr[0][idx], tr[1][idx], tr[2][idx]).backward()
            if dev.type == "cuda":
                torch.cuda.synchronize()
            return (time.time() - t) / k

        seconds_per_step(3)
        per_step = seconds_per_step(20) * 1.1
        opt.zero_grad(set_to_none=True)
        del probe
        planned = int(args.time_budget * 60 / per_step)
        step_limit = max(1, min(steps_per_epoch * args.epochs, planned))
        full_epochs = step_limit // steps_per_epoch
        args.epochs = max(1, -(-step_limit // steps_per_epoch))
        print(f"time budget {args.time_budget:.0f} min, {per_step * 1000:.0f} ms per step: "
              f"{step_limit:,} steps, {full_epochs} full epoch(s) and {step_limit - full_epochs * steps_per_epoch:,} more",
              flush=True)

    total_steps = step_limit or steps_per_epoch * args.epochs
    warmup = min(200, total_steps // 10 + 1)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / warmup) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * min(s, total_steps) / total_steps))))

    print(f"training {len(train_idx):,} positions, {args.epochs} epochs x {steps_per_epoch} steps, hidden {args.hidden}", flush=True)
    start = time.time()
    done = 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        perm = torch.randperm(len(train_idx), device=dev)
        running = 0.0
        stop = False
        for i in range(steps_per_epoch):
            if step_limit is not None and done >= step_limit:
                stop = True
                break
            if args.time_budget and time.time() - start >= args.time_budget * 60:
                stop = True
                break
            idx = perm[i * args.batch:(i + 1) * args.batch]
            loss = loss_on(tr[0][idx], tr[1][idx], tr[2][idx])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            model.clip()
            sched.step()
            running += loss.item()
            done += 1
        model.eval()
        with torch.no_grad():
            val = sum(loss_on(va[0][j:j + 65536], va[1][j:j + 65536], va[2][j:j + 65536]).item() * len(va[2][j:j + 65536])
                      for j in range(0, n_val, 65536)) / n_val
        print(f"epoch {epoch:3d}  train {running / max(1, done - (epoch - 1) * steps_per_epoch):.5f}  val {val:.5f}  lr {sched.get_last_lr()[0]:.2e}  "
              f"{time.time() - start:.0f}s", flush=True)
        if stop:
            print(f"time budget reached after {done:,} steps", flush=True)
            break

    export(model, args.out)
    torch.save(model.state_dict(), args.out.rsplit(".", 1)[0] + ".pt")
    q = quantize(model)
    with torch.no_grad():
        for fen in CHECK_FENS:
            u, t = fen_features(fen)
            pad = lambda f: torch.tensor([f + [PAD] * (32 - len(f))], device=dev)
            raw = float(model(pad(u), pad(t))[0]) * SCALE
            print(f"check: quantized {quantized_eval(q, fen):6d}  float {raw:8.1f}  {fen}", flush=True)


if __name__ == "__main__":
    main()
