import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRAINER = ROOT / "trainer" / "train.py"
SOURCE = ROOT / "data" / "data-g4a-2026-11-24.bin"
SMOKE = ROOT / "data" / "smoke.bin"
BASELINE = "0bc1f5d"  # trainer/train.py as it was before --total-steps / --snapshot-steps
RECORD = 32
LR = 0.001
N = 300


def run(trainer, data, out, *extra, cwd=None, stream=True):
    cmd = [sys.executable, str(trainer), "--data", str(data), "--out", str(out), "--hidden", "16", "--epochs", "3",
           "--batch", "256", "--lr", str(LR), "--wdl", "0.4", "--save-steps", "25", "--device", "cpu"]
    if stream:
        cmd += ["--stream", "65536"]
    cmd += [str(x) for x in extra]
    env = dict(os.environ, OMP_NUM_THREADS="2", MKL_NUM_THREADS="2")
    return subprocess.run(cmd, cwd=str(cwd or ROOT), env=env, capture_output=True, text=True)


def expected_lr(step, total):
    """The trainer's schedule: warmup to min(200, total // 10 + 1) steps, cosine to 2% of the peak at `total`."""
    warmup = min(200, max(1, total // 10 + 1))
    return LR * min(1.0, (step + 1) / warmup) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * min(step, total) / total)))


def load(path, weights_only=True):
    import torch
    return torch.load(path, map_location="cpu", weights_only=weights_only)


def same(a, b):
    import numpy as np
    import torch
    if isinstance(a, torch.Tensor):
        return isinstance(b, torch.Tensor) and a.dtype == b.dtype and a.shape == b.shape and torch.equal(a, b)
    if isinstance(a, np.ndarray):
        return isinstance(b, np.ndarray) and a.dtype == b.dtype and np.array_equal(a, b)
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return type(a) is type(b) and len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


class TotalStepsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SOURCE.exists():
            raise unittest.SkipTest(f"source data missing: {SOURCE}")
        cls.tmp = Path(tempfile.mkdtemp(prefix="total-steps-"))
        with open(SOURCE, "rb") as f:
            data = f.read(90_000 * RECORD)
        cls.small, cls.large = cls.tmp / "small.bin", cls.tmp / "large.bin"
        cls.small.write_bytes(data[:30_000 * RECORD])  # ~113 steps per epoch: N spans 3 epochs
        cls.large.write_bytes(data)  # ~347 steps per epoch: N ends inside epoch 1

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def ok(self, r):
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-4000:])

    def test_1_schedule_spans_n_and_stops_at_n_for_any_data_size(self):
        lrs = {}
        for name, data, epochs in (("small", self.small, 3), ("large", self.large, 1)):
            for k in (10, 150):
                r = run(TRAINER, data, self.tmp / f"{name}-stop{k}.nnue", "--total-steps", N, "--stop-after", k)
                self.ok(r)
                self.assertIn(f"training stopped after {k} steps", r.stdout)
                lrs[name, k] = load(self.tmp / f"{name}-stop{k}.train.pt", False)["opt"]["param_groups"][0]["lr"]
            r = run(TRAINER, data, self.tmp / f"{name}.nnue", "--total-steps", N)
            self.ok(r)
            self.assertIn(f"fixed plan: {N} steps over {epochs} epoch(s)", r.stdout)
            self.assertIn(f"training stopped after {N} steps", r.stdout)
            side = load(self.tmp / f"{name}.train.pt", False)
            self.assertEqual(side["progress"]["step"], N)
            self.assertEqual((side["plan"]["total_steps"], side["plan"]["fixed_steps"]), (N, N))
            self.assertEqual(json.loads((self.tmp / f"{name}.state.json").read_text())["step"], N)
            lrs[name, N] = side["opt"]["param_groups"][0]["lr"]
        for k in (10, 150, N):
            self.assertEqual(lrs["small", k], lrs["large", k], f"LR after {k} steps depends on the data size")
            self.assertAlmostEqual(lrs["small", k], expected_lr(k, N), places=12)
        r = run(TRAINER, self.small, self.tmp / "x.nnue", "--total-steps", N, "--time-budget", 1)
        self.assertEqual(r.returncode, 2)
        self.assertIn("cannot be combined", r.stderr)
        r = run(TRAINER, self.small, self.tmp / "x.nnue", "--total-steps", N, stream=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("need --stream", r.stderr)

    def test_3_default_is_unchanged_from_baseline_trainer(self):
        if not SMOKE.exists():
            self.skipTest(f"smoke data missing: {SMOKE}")
        g = subprocess.run(["git", "-C", str(ROOT), "show", f"{BASELINE}:trainer/train.py"], capture_output=True)
        if g.returncode:
            self.skipTest(f"baseline trainer unavailable: {g.stderr.decode()[-200:]}")
        base = self.tmp / "default-baseline"
        base.mkdir()
        (base / "train.py").write_bytes(g.stdout)
        outs = {}
        for label, trainer, extra in (("baseline", base / "train.py", ()), ("new", TRAINER, ()),
                                      ("new-explicit-0", TRAINER, ("--total-steps", 0))):
            d = self.tmp / f"default-{label}"
            d.mkdir(exist_ok=True)
            r = run(trainer, SMOKE, "net.nnue", "--epochs", 2, *extra, cwd=d)
            self.ok(r)
            outs[label] = re.sub(r"\b\d+s\b", "Ns", r.stdout)  # elapsed seconds are the only expected difference
        for label in ("new", "new-explicit-0"):
            d = self.tmp / f"default-{label}"
            self.assertEqual(outs[label], outs["baseline"], f"{label}: stdout differs")
            self.assertEqual((d / "net.nnue").read_bytes(), (base / "net.nnue").read_bytes(), f"{label}: .nnue differs")
            self.assertTrue(same(load(d / "net.pt"), load(base / "net.pt")), f"{label}: weights differ")
            a, b = (json.loads((x / "net.state.json").read_text()) for x in (d, base))
            a.pop("utc"), b.pop("utc")
            self.assertEqual(a, b)
            sa, sb = load(d / "net.train.pt", False), load(base / "net.train.pt", False)
            for s in (sa, sb):
                # A timestamp, and the key words of NumPy's global RNG, which the trainer never seeds or uses: both
                # differ between any two runs, including two runs of the baseline trainer itself.
                s["progress"].pop("utc")
                s["rng"]["numpy"] = s["rng"]["numpy"][:1] + s["rng"]["numpy"][2:]
            self.assertTrue(same(sa, sb), f"{label}: .train.pt differs")
            self.assertNotIn("fixed_steps", sa["plan"])
            self.assertEqual(list(d.glob("net.s*.pt")), [])

    def test_4_snapshots_at_exactly_the_requested_steps(self):
        r = run(TRAINER, self.large, self.tmp / "snap.nnue", "--total-steps", N, "--snapshot-steps", "100,200,300")
        self.ok(r)
        for k in (100, 200, 300):
            self.assertIn(f"snapshot step {k}", r.stdout)
        self.assertEqual(sorted(p.name for p in self.tmp.glob("snap.s*.pt")),
                         ["snap.s100.pt", "snap.s200.pt", "snap.s300.pt"])
        final = load(self.tmp / "snap.pt")  # the rolling checkpoint, rewritten every 25 steps
        self.assertEqual(load(self.tmp / "snap.train.pt", False)["progress"]["step"], N)
        self.assertTrue(same(load(self.tmp / "snap.s300.pt"), final))
        for k in (100, 200):
            r = run(TRAINER, self.large, self.tmp / f"ref{k}.nnue", "--total-steps", N, "--stop-after", k)
            self.ok(r)
            snap = load(self.tmp / f"snap.s{k}.pt")
            self.assertTrue(same(snap, load(self.tmp / f"ref{k}.pt")), f"snapshot {k} is not the state after {k} steps")
            self.assertFalse(same(snap, final), f"snapshot {k} was overwritten by later training")
        r = run(TRAINER, self.large, self.tmp / "bad.nnue", "--total-steps", 100, "--snapshot-steps", "50,150")
        self.assertEqual(r.returncode, 2)
        self.assertIn("must not exceed", r.stderr)


if __name__ == "__main__":
    unittest.main()
