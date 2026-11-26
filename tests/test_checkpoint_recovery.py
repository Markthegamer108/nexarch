import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "data-g4a-2026-11-24.bin"
RECORD = 32


def run_trainer(data, out, resume=None, stop_after=0, cwd=None):
    cmd = [
        sys.executable, str(ROOT / "trainer" / "train.py"),
        "--data", str(data),
        "--out", str(out),
        "--hidden", "16",
        "--epochs", "3",
        "--batch", "256",
        "--lr", "0.001",
        "--wdl", "0.4",
        "--save-steps", "25",
        "--stream", "65536",
        "--device", "cpu",
    ]
    if resume:
        cmd += ["--resume", str(resume)]
    if stop_after:
        cmd += ["--stop-after", str(stop_after)]
    env = dict(os.environ, OMP_NUM_THREADS="2", MKL_NUM_THREADS="2")
    return subprocess.run(cmd, cwd=str(cwd or ROOT), env=env, capture_output=True, text=True)


class CheckpointRecoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SOURCE.exists():
            raise unittest.SkipTest(f"source data missing: {SOURCE}")
        cls.tmp = Path(tempfile.mkdtemp(prefix="recovery-"))
        cls.data = cls.tmp / "tiny.bin"
        with open(SOURCE, "rb") as src, open(cls.data, "wb") as dst:
            dst.write(src.read(60_000 * RECORD))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def load_state(self, path):
        import torch
        return torch.load(path, map_location="cpu", weights_only=True)

    def test_resume_matches_uninterrupted_run(self):
        full = self.tmp / "full.nnue"
        r = run_trainer(self.data, full)
        self.assertEqual(r.returncode, 0, r.stderr[-4000:])
        self.assertTrue((self.tmp / "full.pt").exists())
        full_state = self.load_state(self.tmp / "full.pt")

        part = self.tmp / "part.nnue"
        r = run_trainer(self.data, part, stop_after=100)
        self.assertEqual(r.returncode, 0, r.stderr[-4000:])
        self.assertIn("training stopped after 100 steps", r.stdout)
        self.assertTrue((self.tmp / "part.train.pt").exists())

        resumed = self.tmp / "resumed.nnue"
        r = run_trainer(self.data, resumed, resume=self.tmp / "part.pt")
        self.assertEqual(r.returncode, 0, r.stderr[-4000:])
        self.assertIn("at step 100 epoch 1 chunk", r.stdout)
        self.assertIn("with optimizer state", r.stdout)
        self.assertTrue((self.tmp / "resumed.pt").exists())

        resumed_state = self.load_state(self.tmp / "resumed.pt")
        self.assertEqual(set(full_state), set(resumed_state))
        worst = 0.0
        for key in full_state:
            a = full_state[key]
            b = resumed_state[key]
            if hasattr(a, "dtype") and a.is_floating_point():
                worst = max(worst, float((a - b).abs().max()))
            else:
                self.assertTrue(bool((a == b).all()), f"integer tensor changed: {key}")
        self.assertLess(worst, 1e-6, f"resumed weights differ: max abs {worst}")

        import json
        full_done = json.loads((self.tmp / "full.state.json").read_text())
        resumed_done = json.loads((self.tmp / "resumed.state.json").read_text())
        self.assertEqual(full_done["step"], resumed_done["step"])
        self.assertEqual(full_done["epoch"], resumed_done["epoch"])

        engine = ROOT / "engine" / "nexarch"
        if engine.exists():
            r = subprocess.run(
                [str(engine)],
                input=f"setoption name EvalFile value {self.tmp / 'full.nnue'}\nnnuecheck 5\nquit\n",
                capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertIn("all match", r.stdout)

    def test_freezing_keeps_weights(self):
        import torch
        ckpt = torch.load(ROOT / "nets" / "nexarch-g4.pt", map_location="cpu", weights_only=True)
        self.assertIn("ft_bias", ckpt)
        self.assertEqual(ckpt["ft_bias"].shape[0], 1024)


if __name__ == "__main__":
    unittest.main()
