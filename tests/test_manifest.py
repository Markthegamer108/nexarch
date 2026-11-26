#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
"""Manifest digest fields must be unambiguously labeled.

Regression guard: a blake2b-16 digest must never be stored under a bare
``sha`` or ``sample_sha`` key (which implies SHA-256). Every manifest must
carry an explicitly-labeled ``blake2b_16`` field and a full ``sha256`` field
that matches the file's actual SHA-256.
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MAKE_EVALSET = ROOT / "tools" / "make_evalset.py"
WRITE_MANIFEST = ROOT / "tools" / "write_manifest.py"

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])


def write_bin(path, n):
    rec = np.zeros(n, dtype=RECORD)
    rng = np.random.default_rng(7)
    rec["score"] = rng.integers(-5000, 5000, size=n).astype("<i2")
    rec["result"] = rng.integers(0, 3, size=n).astype("u1")
    rec["stm"] = rng.integers(0, 2, size=n).astype("u1")
    rec["occ"] = rng.integers(0, 2**32, size=n).astype(np.uint64)
    rec["pcs"] = rng.integers(0, 16, size=(n, 16), dtype=np.uint8)
    rec["fullmove"] = rng.integers(1, 100, size=n).astype("<u2")
    rec.tofile(path)


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class ManifestLabelingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="manifest-"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, script, *args):
        return subprocess.run(
            [sys.executable, str(script), *args],
            cwd=str(ROOT), capture_output=True, text=True,
        )

    def test_make_evalset_labels_digests_unambiguously(self):
        binp = self.tmp / "src.bin"
        write_bin(binp, 50)
        out = self.tmp / "out.bin"
        r = self._run(MAKE_EVALSET, "--bin", str(binp), "--out", str(out),
                      "--month", "2024-05")
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        mp = str(out) + ".json"
        man = json.loads(Path(mp).read_text())
        # blake2b-16 must be under blake2b_16 (32 hex chars), never bare "sha"
        self.assertIn("blake2b_16", man)
        self.assertEqual(len(man["blake2b_16"]), 32)
        self.assertNotIn("sha", man, "bare 'sha' key must not hold blake2b-16")
        self.assertNotIn("sample_sha", man)
        # full SHA-256 must be present and match the file
        self.assertIn("sha256", man)
        self.assertEqual(len(man["sha256"]), 64)
        self.assertEqual(man["sha256"], file_sha256(out))

    def test_write_manifest_labels_digests_unambiguously(self):
        binp = self.tmp / "tiny.bin"
        write_bin(binp, 50)
        out = self.tmp / "manifest.json"
        r = self._run(WRITE_MANIFEST, "--bin", str(binp), "--month", "2024-05",
                      "--source", "test", "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        man = json.loads(out.read_text())
        self.assertIn("blake2b_16", man)
        self.assertEqual(len(man["blake2b_16"]), 32)
        self.assertNotIn("sample_sha", man)
        self.assertNotIn("sha", man)
        self.assertIn("sha256", man)
        self.assertEqual(len(man["sha256"]), 64)
        self.assertEqual(man["sha256"], file_sha256(binp))


if __name__ == "__main__":
    unittest.main()
