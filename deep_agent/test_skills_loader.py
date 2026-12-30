import tempfile
import unittest
from pathlib import Path

from .skills_loader import list_skill_files, read_skill_file


class SkillsLoaderTests(unittest.TestCase):
    def test_real_afsim_generate_skill_catalog_and_query(self):
        listing = list_skill_files("templates")
        self.assertTrue(listing["available"])
        paths = [entry["path"] for entry in listing["entries"]]
        self.assertIn("templates/zone/zones.txt", paths)
        self.assertIn("templates/processor/script_processor.txt", paths)
        self.assertIn("templates/weapon/explicit_missile.txt", paths)

        error_hit = read_skill_file("refs/errors-ref.md", query="MasterTrackList")
        self.assertTrue(error_hit["ok"])
        self.assertGreater(error_hit["matches"], 0)
        self.assertIn("internal_link", error_hit["content"])

        quick = read_skill_file("refs/quick-ref.md", start_line=1, max_lines=60)
        self.assertTrue(quick["ok"])
        self.assertIn("黄金法则", quick["content"])

    def test_reject_traversal_and_binary_or_missing_files(self):
        for bad in ("../README.md", "/etc/passwd", "refs/../../secret.txt", ".env"):
            with self.assertRaises(ValueError):
                read_skill_file(bad)
        with self.assertRaises(ValueError):
            list_skill_files("../")
        with self.assertRaises(ValueError):
            read_skill_file("refs/does_not_exist.md")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.py").write_text("print(1)", encoding="utf8")
            with self.assertRaises(ValueError):
                read_skill_file("bad.py", base=root)
