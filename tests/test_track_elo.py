import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "track_elo.py"


def results_file(path, cand, gen4):
    data = {
        "opponents": [
            {"opponent": "Other", "candidate": {"elo": 0.0}, "gen4": {"elo": 0.0}},
            {"opponent": "Stockfish 19", "candidate": {"elo": cand}, "gen4": {"elo": gen4}},
        ]
    }
    Path(path).write_text(json.dumps(data))


class TrackEloTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, results, history, *extra):
        return subprocess.run(
            [sys.executable, str(TOOL), str(results), "--history", str(history), *extra],
            capture_output=True, text=True,
        )

    def test_target_reached_exits_zero_with_alert(self):
        results = self.dir / "results.json"
        history = self.dir / "history.json"
        results_file(results, -169.9, -470.0)
        r = self.run_tool(results, history, "--label", "test", "--alert")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("TARGET REACHED", r.stdout)
        entries = json.loads(history.read_text())
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]["target_reached"])
        self.assertAlmostEqual(entries[0]["gain_vs_baseline"], 300.1, places=1)
        self.assertAlmostEqual(entries[0]["gain_vs_gen4"], 300.1, places=1)

    def test_shortfall_exits_one_with_alert(self):
        results = self.dir / "results.json"
        history = self.dir / "history.json"
        results_file(results, -400.0, -470.0)
        r = self.run_tool(results, history, "--alert")
        self.assertEqual(r.returncode, 1)
        self.assertFalse(json.loads(history.read_text())[0]["target_reached"])

    def test_history_is_appended(self):
        results = self.dir / "results.json"
        history = self.dir / "history.json"
        results_file(results, -300.0, -350.0)
        self.assertEqual(self.run_tool(results, history).returncode, 0)
        self.assertEqual(self.run_tool(results, history).returncode, 0)
        self.assertEqual(len(json.loads(history.read_text())), 2)

    def test_missing_stockfish_is_an_error(self):
        results = self.dir / "results.json"
        history = self.dir / "history.json"
        results.write_text(json.dumps({"opponents": [{"opponent": "Other"}]}))
        r = self.run_tool(results, history)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not found", r.stderr)

    def test_panel_results_parse(self):
        panel = ROOT / "panel" / "results.json"
        if not panel.exists():
            self.skipTest("panel/results.json missing")
        history = self.dir / "history.json"
        r = self.run_tool(panel, history)
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = json.loads(history.read_text())[0]
        self.assertAlmostEqual(entry["candidate_elo_vs_sf19"], -470.4, places=1)
        self.assertAlmostEqual(entry["gen4_elo_vs_sf19"], -470.4, places=1)


if __name__ == "__main__":
    unittest.main()
