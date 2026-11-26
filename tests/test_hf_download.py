import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from hf_download import human, remote_sha, select_files


class HfDownloadTest(unittest.TestCase):
    def entries(self):
        return [
            {"type": "directory", "path": "binpacks", "size": 0},
            {"type": "file", "path": "binpacks/a.bin", "size": 100, "lfs": {"oid": "a" * 64}},
            {"type": "file", "path": "binpacks/b.bin", "size": 200, "lfs": {"oid": "b" * 64}},
            {"type": "file", "path": "README.md", "size": 50},
        ]

    def test_selects_files_by_glob(self):
        selected, total = select_files(self.entries(), ["binpacks/*.bin"])
        self.assertEqual([e["path"] for e in selected], ["binpacks/a.bin", "binpacks/b.bin"])
        self.assertEqual(total, 300)

    def test_directory_entries_are_ignored(self):
        selected, _ = select_files(self.entries(), [])
        self.assertNotIn("binpacks", [e["path"] for e in selected])

    def test_max_files_and_max_bytes(self):
        selected, total = select_files(self.entries(), ["binpacks/*.bin"], max_files=1)
        self.assertEqual(len(selected), 1)
        self.assertEqual(total, 100)
        selected, total = select_files(self.entries(), ["binpacks/*.bin"], max_bytes=150)
        self.assertEqual([e["path"] for e in selected], ["binpacks/a.bin"])
        self.assertEqual(total, 100)

    def test_remote_sha_only_accepts_lfs_sha256(self):
        self.assertEqual(remote_sha({"lfs": {"oid": "a" * 64}}), "a" * 64)
        self.assertEqual(remote_sha({"oid": "a" * 40}), "")
        self.assertEqual(remote_sha({}), "")

    def test_human(self):
        self.assertEqual(human(999), "999 B")
        self.assertEqual(human(1024), "1.0 KiB")
        self.assertEqual(human(1536), "1.5 KiB")


if __name__ == "__main__":
    unittest.main()
