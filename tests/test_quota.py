import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "kaggle" / "lib.sh"


class QuotaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.stub = self.dir / "kaggle"
        self.stub.write_text(
            "#!/bin/sh\n"
            "printf 'resource used remaining total\\n'\n"
            "printf 'GPU 0h %s 30h\\n' \"$QUOTA_GPU\"\n"
        )
        self.stub.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def minutes(self, value):
        env = dict(os.environ, KAGGLE=str(self.stub), QUOTA_GPU=value)
        r = subprocess.run(
            ["bash", "-c", f'. "{LIB}"; quota_minutes'],
            cwd=str(ROOT), env=env, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return int(r.stdout.strip())

    def test_hours_minutes_days(self):
        self.assertEqual(self.minutes("1.25h"), 75)
        self.assertEqual(self.minutes("30.00h"), 1800)
        self.assertEqual(self.minutes("75m"), 75)
        self.assertEqual(self.minutes("2d"), 2880)
        self.assertEqual(self.minutes("0.00h"), 0)

    def test_malformed_is_zero(self):
        self.assertEqual(self.minutes("unknown"), 0)

    def test_launchers_check_quota_before_pushing(self):
        for name in ("launch-train-g5-h1024.sh", "launch-train-g5-full.sh", "retrain-weekly.sh"):
            text = (ROOT / "kaggle" / name).read_text()
            self.assertIn("quota_minutes", text, name)
            self.assertIn("NEED=", text, name)
            self.assertLess(text.index("quota_minutes"), text.index("push_kernel"), name)
            self.assertIn("REM_MIN", text, name)


if __name__ == "__main__":
    unittest.main()
