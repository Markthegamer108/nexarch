#!/usr/bin/env python3
"""NXNN v2 (king-bucketed inputs, material output buckets): trainer <-> engine consistency.

Pure Python checks run everywhere; the engine checks need engine/nexarch built.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "trainer"))
from train import (NNUE, RECORD, FeatureSet, decode, export, fen_bucket, fen_features, float_eval, out_buckets,
                   quantize, quantized_eval, read_nnue, warm_start)

sys.path.insert(0, str(ROOT / "tools"))
from widen import widen

ENGINE = ROOT / "engine" / "nexarch"
CONFIGS = [(1, 1, False), (16, 8, False), (16, 8, True), (1, 8, True), (16, 1, True)]


def random_positions(n, seed=1):
    """Random placements (not necessarily legal) with one king each: every king square and bucket gets used."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        squares = rng.permutation(64)
        count = int(rng.integers(2, 33))
        pieces = [(0, 5, int(squares[0])), (1, 5, int(squares[1]))]
        pieces += [(int(rng.integers(2)), int(rng.integers(5)), int(sq)) for sq in squares[2:count]]
        out.append((int(rng.integers(2)), pieces))
    return out


def to_fen(stm, pieces):
    board = [None] * 64
    for color, ptype, sq in pieces:
        board[sq] = "PNBRQKpnbrqk"[color * 6 + ptype]
    rows = []
    for rank in range(7, -1, -1):
        row, empty = "", 0
        for file in range(8):
            p = board[rank * 8 + file]
            if p is None:
                empty += 1
            else:
                row, empty = row + (str(empty) if empty else "") + p, 0
        rows.append(row + (str(empty) if empty else ""))
    return "/".join(rows) + (" w" if stm == 0 else " b") + " - - 0 1"


def to_records(positions):
    rec = np.zeros(len(positions), RECORD)
    for i, (stm, pieces) in enumerate(positions):
        by_square = sorted((sq, color * 6 + ptype) for color, ptype, sq in pieces)
        rec[i]["occ"] = sum(1 << sq for sq, _ in by_square)
        pcs = np.zeros(16, np.uint8)
        for k, (_, code) in enumerate(by_square):
            pcs[k // 2] |= code << ((k & 1) * 4)
        rec[i]["pcs"] = pcs
        rec[i]["stm"] = stm
    return rec


def random_model(hidden, fs, seed=0):
    torch.manual_seed(seed)
    model = NNUE(hidden, fs)
    with torch.no_grad():
        model.ft_bias.uniform_(0.0, 0.5)
        model.out.weight.uniform_(-1.5, 1.5)
        model.out.bias.uniform_(-0.2, 0.2)
    return model.eval()


class FeatureTest(unittest.TestCase):
    def test_decode_matches_fen_features(self):
        positions = random_positions(400)
        rec = to_records(positions)
        fens = [to_fen(*p) for p in positions]
        for ib, ob, mirror in CONFIGS:
            fs = FeatureSet(ib, ob, mirror)
            us, them = decode(rec, chunk=97, fs=fs)
            bk = out_buckets(rec, fs)
            for i, fen in enumerate(fens):
                u, t = fen_features(fen, fs)
                self.assertEqual(sorted(x for x in us[i] if x != fs.inputs), sorted(u), (ib, ob, mirror, fen))
                self.assertEqual(sorted(x for x in them[i] if x != fs.inputs), sorted(t), (ib, ob, mirror, fen))
                self.assertEqual(0 if bk is None else int(bk[i]), fen_bucket(fen, fs))

    def test_mirroring_keeps_kings_on_files_a_to_d(self):
        fs = FeatureSet(16, 8, True)
        for stm, pieces in random_positions(200, seed=2):
            u, t = fen_features(to_fen(stm, pieces), fs)
            for feats, persp in ((u, stm), (t, 1 - stm)):
                own_king = [f % 768 for f in feats if (f % 768) // 64 == 5 and f % 768 < 384]
                self.assertEqual(len(own_king), 1)
                self.assertLess(own_king[0] % 64 % 8, 4)


class WarmStartTest(unittest.TestCase):
    def setUp(self):
        self.v1 = random_model(32, FeatureSet())
        self.fens = [to_fen(*p) for p in random_positions(150, seed=3)]

    def test_unmirrored_warm_start_is_v1(self):
        v2 = NNUE(32, FeatureSet(16, 8, False))
        warm_start(v2, self.v1.state_dict())
        q1, q2 = quantize(self.v1), quantize(v2)
        for fen in self.fens:
            self.assertAlmostEqual(float_eval(v2, fen), float_eval(self.v1, fen), places=3)
            self.assertEqual(quantized_eval(q2, fen, v2.fs), quantized_eval(q1, fen))

    def test_flipped_warm_start_is_v1_when_both_kings_on_e_to_h(self):
        v2 = NNUE(32, FeatureSet(16, 8, True))
        warm_start(v2, self.v1.state_dict(), flip=True)
        q1, q2 = quantize(self.v1), quantize(v2)
        checked = 0
        for stm, pieces in random_positions(400, seed=4):
            if all(sq % 8 >= 4 for _, ptype, sq in pieces if ptype == 5):
                fen = to_fen(stm, pieces)
                self.assertEqual(quantized_eval(q2, fen, v2.fs), quantized_eval(q1, fen))
                checked += 1
        self.assertGreater(checked, 50)

    def test_widen_keeps_the_function(self):
        model = random_model(32, FeatureSet(16, 8, True), seed=5)
        wide = NNUE(64, model.fs)
        wide.load_state_dict(widen(model.state_dict(), 64))
        qa, qb = quantize(model), quantize(wide)
        self.assertTrue(np.all(qb[2][:, 32:64] == 0) and np.all(qb[2][:, 96:] == 0))
        for fen in self.fens:
            self.assertAlmostEqual(float_eval(wide, fen), float_eval(model, fen), places=3)
            self.assertEqual(quantized_eval(qb, fen, wide.fs), quantized_eval(qa, fen, model.fs))


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nnue-v2-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_v2_roundtrip_and_output_limit(self):
        model = random_model(48, FeatureSet(16, 8, True), seed=6)
        with torch.no_grad():
            model.out.weight[0, 0] = 1.98  # the clip limit must still quantize within +-127
        model.clip()
        q = quantize(model)
        export(model, str(self.tmp / "net.nnue"))
        hidden, fs, ft_w, ft_b, out_w, out_b, block_w, block_b = read_nnue(str(self.tmp / "net.nnue"))
        self.assertIsNone(block_w)
        self.assertIsNone(block_b)
        self.assertEqual((hidden, fs.key()), (48, model.fs.key()))
        for a, b in zip((ft_w, ft_b, out_w, out_b), q):
            self.assertTrue(np.array_equal(a, b))
        self.assertLessEqual(int(np.abs(out_w).max()), 127)
        size = 4 + 5 * 4 + 64 + (16 * 768 * 48 + 48 + 8 * 96) * 2 + 8 * 4
        self.assertEqual((self.tmp / "net.nnue").stat().st_size, size)

    @unittest.skipUnless(ENGINE.exists(), "engine/nexarch not built")
    def test_engine_agrees_with_trainer(self):
        fens = [to_fen(*p) for p in random_positions(150, seed=7)]
        v1 = random_model(32, FeatureSet())
        export(v1, str(self.tmp / "v1.nnue"))
        copy = NNUE(32, FeatureSet(16, 8, False))
        warm_start(copy, v1.state_dict())
        export(copy, str(self.tmp / "copy.nnue"))
        nodes = {}
        for name in ("v1", "copy"):
            out = self.engine(f"setoption name EvalFile value {self.tmp / name}.nnue\nbench 6\n")
            nodes[name] = [line for line in out.splitlines() if line.startswith("Bench:")][0].split()[1]
        self.assertEqual(nodes["v1"], nodes["copy"], "an unmirrored bucket copy must search exactly like v1")
        for i, fs in enumerate((FeatureSet(16, 8, True), FeatureSet(16, 8, False), FeatureSet(1, 8, True))):
            model = random_model(32, fs, seed=10 + i)
            path = self.tmp / f"r{i}.nnue"
            export(model, str(path))
            q = quantize(model)
            cmds = [f"setoption name EvalFile value {path}"] + [f"position fen {f}\neval" for f in fens] + ["nnuecheck 20"]
            out = self.engine("\n".join(cmds) + "\n")
            got = [int(line.split()[1]) for line in out.splitlines() if line.startswith("eval: ")]
            self.assertEqual(got, [quantized_eval(q, f, fs) for f in fens], fs.describe())
            self.assertIn("all match", out.splitlines()[-1])

    def engine(self, commands):
        r = subprocess.run([str(ENGINE)], input=commands + "quit\n", capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return r.stdout


class TrainTest(unittest.TestCase):
    """--resume of a bucketed run continues exactly where a full run would be."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="nnue-v2-train-"))
        rec = to_records(random_positions(6000, seed=8))
        rec["score"] = np.random.default_rng(9).integers(-600, 600, len(rec))
        rec["result"] = 1
        rec.tofile(cls.tmp / "data.bin")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_train(self, out, *extra):
        cmd = [sys.executable, str(ROOT / "trainer" / "train.py"), "--data", str(self.tmp / "data.bin"),
               "--out", str(self.tmp / out), "--hidden", "32", "--batch", "256", "--lr", "0.01", "--wdl", "0.3",
               "--stream", "65536", "--total-steps", "40", "--save-steps", "10", "--device", "cpu",
               "--input-buckets", "16", "--mirror", "--output-buckets", "8", *map(str, extra)]
        return subprocess.run(cmd, cwd=str(ROOT), env=dict(os.environ, OMP_NUM_THREADS="2"),
                              capture_output=True, text=True)

    def test_resume_matches_full_run(self):
        r = self.run_train("full.nnue")
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        r = self.run_train("part.nnue", "--stop-after", 20)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        r = self.run_train("resumed.nnue", "--resume", self.tmp / "part.pt")
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        self.assertIn("with optimizer state", r.stdout)
        a = torch.load(self.tmp / "full.pt", weights_only=True)
        b = torch.load(self.tmp / "resumed.pt", weights_only=True)
        self.assertEqual(set(a), set(b))
        self.assertIn("nnue_layout", a)
        for key in a:
            self.assertTrue(torch.allclose(a[key].float(), b[key].float(), atol=1e-6), key)
        self.assertEqual((self.tmp / "full.nnue").read_bytes(), (self.tmp / "resumed.nnue").read_bytes())
        r = subprocess.run([sys.executable, str(ROOT / "trainer" / "train.py"), "--data", str(self.tmp / "data.bin"),
                            "--out", str(self.tmp / "bad.nnue"), "--hidden", "32", "--stream", "65536",
                            "--total-steps", "40", "--device", "cpu", "--resume", str(self.tmp / "part.pt")],
                           cwd=str(ROOT), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("options describe", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
