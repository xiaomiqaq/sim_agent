import tempfile
import unittest
from pathlib import Path

from .references import MAX_BYTES, MAX_HITS, search


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.docs = self.root / "afsim_doc/html/_sources/docs"
        self.docs.mkdir(parents=True)

    def test_exact_name_first_line_numbers_and_limit(self):
        for i in range(9):
            (self.docs / f"demo{i}.rst.txt").write_text("sample", encoding="utf8")
        (self.docs / "sample.rst.txt").write_text("标题\nSample\n示例", encoding="utf8")
        result = search(self.root, "docs", "SAMPLE")
        self.assertTrue(result["available"])
        self.assertEqual(len(result["hits"]), MAX_HITS)
        first = result["hits"][0]
        self.assertEqual(first["path"], "afsim_doc/html/_sources/docs/sample.rst.txt")
        self.assertEqual(first["line"], 2)
        self.assertIn("示例", first["excerpt"])

    def test_scope_and_literal_only(self):
        self.assertFalse(search(self.root, "demos", "term")["available"])
        for name in ("afsim_demo", "afsim_demos"):
            demo = self.root / name
            demo.mkdir()
            (demo / "readme.md").write_text("term")
            (demo / "mission.log").write_text("term")
            (demo / "oversized.txt").write_bytes(b"term" + b"a" * MAX_BYTES)
            (demo / "binary.txt").write_bytes(b"term\x00")
            (demo / ".config").mkdir()
            (demo / ".config/notes.txt").write_text("term")

        self.assertEqual(len(search(self.root, "demos", "term")["hits"]), 2)
        self.assertFalse(search(self.root, "demos", ".*")["hits"])
        self.assertFalse(search(self.root, "docs", "term")["hits"])
        with self.assertRaises(ValueError):
            search(self.root, "../", "term")
        with self.assertRaises(ValueError):
            search(self.root, "docs", "  ")

    def test_hardlinks_are_excluded(self):
        source = self.root / "unrelated.txt"
        source.write_text("private")
        try:
            (self.docs / "copy.txt").hardlink_to(source)
        except PermissionError:
            self.skipTest("File system disallows creating hard links")
        self.assertFalse(search(self.root, "docs", "private")["hits"])
