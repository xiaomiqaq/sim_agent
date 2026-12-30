import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_submodule_root_and_env_override(self):
        top = list_skill_files()
        self.assertTrue(top["available"])
        self.assertEqual(top["root"], "afsim-generate")
        entry_paths = [entry["path"] for entry in top["entries"]]
        self.assertIn("SKILL.md", entry_paths)
        self.assertNotIn(".git", entry_paths)

        skill_doc = read_skill_file("SKILL.md", start_line=1, max_lines=20)
        self.assertTrue(skill_doc["ok"])
        self.assertIn("AFSIM Skill", skill_doc["content"])

        with tempfile.TemporaryDirectory() as tmp:
            empty_root = Path(tmp)
            with self.assertRaisesRegex(ValueError, r"git submodule update --init"):
                list_skill_files(base=empty_root)
            with self.assertRaisesRegex(ValueError, r"git submodule update --init"):
                read_skill_file("SKILL.md", base=empty_root)

            custom_root = empty_root / "custom-skill"
            custom_root.mkdir()
            (custom_root / "SKILL.md").write_text("# Custom AFSIM Skill\n", encoding="utf8")
            with patch.dict(os.environ, {"AFSIM_SKILL_DIR": str(custom_root)}):
                loaded = read_skill_file("SKILL.md", max_lines=10)
                self.assertEqual(loaded["ok"], True)
                self.assertIn("Custom AFSIM Skill", loaded["content"])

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
            (root / "SKILL.md").write_text("# Temp Skill\n", encoding="utf8")
            (root / "bad.py").write_text("print(1)", encoding="utf8")
            with self.assertRaises(ValueError):
                read_skill_file("bad.py", base=root)
