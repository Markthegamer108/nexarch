#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
"""End-to-end: tiny .bin position file -> CPU training run -> export NNUE -> nnuecheck.

Runs fully offline on CPU with a tiny network to prove the training pipeline is
kill/resume safe and produces a structurally valid net.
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
TRAIN = ROOT / "trainer" / "train.py"
ENGINE = ROOT / "engine" / "nexarch"

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])


def write_bin(path, n):
    rec = np.zeros(n, dtype=RECORD)
    rec["score"] = 0
    rec["result"] = 0
    rec["stm"] = 0
    rec.tofile(path)


class TinyTrainIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="nexarch-int-"))
        write_bin(cls.tmp / "data.bin", 4096)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_train(self, out, resume=None, stop_after=0):
        env = dict(os.environ, OMP_NUM_THREADS="2")
        cmd = [
            sys.executable, str(TRAIN),
            "--data", str(self.tmp / "data.bin"),
            "--out", str(out),
            "--hidden", "16", "--epochs", "3", "--batch", "64",
            "--lr", "0.01", "--wdl", "0.0", "--save-steps", "5",
            "--stream", "65536", "--device", "cpu",
        ]
        if resume:
            cmd += ["--resume", str(resume)]
        if stop_after:
            cmd += ["--stop-after", str(stop_after)]
        return subprocess.run(cmd, cwd=str(ROOT), env=env,
                              capture_output=True, text=True)

    def test_train_export_nnuecheck(self):
        net = self.tmp / "net.nnue"
        r = self.run_train(net)
        self.assertEqual(r.returncode, 0, r.stderr[-4000:])
        self.assertTrue((self.tmp / "net.nnue").exists(), r.stderr[-2000:])
        r = subprocess.run(
            [str(ENGINE)],
            input=f"setoption name EvalFile value {net}\nnnuecheck 8\nquit\n",
            capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("all match", r.stdout)

    def test_kill_resume_matches_full(self):
        full = self.tmp / "full.nnue"
        part = self.tmp / "part.nnue"
        resumed = self.tmp / "resumed.nnue"

        r = self.run_train(full)
        self.assertEqual(r.returncode, 0, r.stderr[-4000:])

        r = self.run_train(part, stop_after=10)
        self.assertEqual(r.returncode, 0, r.stderr[-4000:])
        self.assertIn("training stopped after 10 steps", r.stdout)

        r = self.run_train(resumed, resume=self.tmp / "part.pt")
        self.assertEqual(r.returncode, 0, r.stderr[-4000:])
        self.assertIn("with optimizer state", r.stdout)
        self.assertTrue((self.tmp / "resumed.pt").exists())

        full_state = torch.load(self.tmp / "full.pt", map_location="cpu", weights_only=True)
        resumed_state = torch.load(self.tmp / "resumed.pt", map_location="cpu", weights_only=True)
        self.assertEqual(set(full_state), set(resumed_state))
        worst = 0.0
        for key in full_state:
            a, b = full_state[key], resumed_state[key]
            if hasattr(a, "dtype") and a.is_floating_point():
                worst = max(worst, float((a - b).abs().max()))
            else:
                self.assertTrue(bool((a == b).all()), f"integer tensor changed: {key}")
        self.assertLess(worst, 1e-6, f"resumed weights differ: max abs {worst}")

        r = subprocess.run(
            [str(ENGINE)],
            input=f"setoption name EvalFile value {resumed}\nnnuecheck 8\nquit\n",
            capture_output=True, text=True, timeout=180,
        )
        self.assertIn("all match", r.stdout)


if __name__ == "__main__":
    unittest.main()
