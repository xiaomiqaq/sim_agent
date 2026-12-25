import json
import tempfile
import unittest
from pathlib import Path

from .storage import Project, Settings, write_json


class SceneMetadataTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Project(Settings(Path(temp.name), {}), "local", "demo")
        self.scene = {
            "title": "展馆",
            "platforms": [{"name": "相机"}, {"name": "相机"}],
            "areas": [{"name": "大厅", "notes": {"access": "公共"}}],
        }

    def save(self, revision, scene):
        self.project.save(
            {**self.project.snapshot(), "scenarioId": revision, "scene": scene, "stage": "generate"}
        )

    def test_immutable_elements_and_plan_context(self):
        self.save("a", self.scene)
        path = self.project.file("metadata", "a.json")
        first = path.read_bytes()
        elements = json.loads(first)["elements"]
        self.assertEqual(len({e["id"] for e in elements}), 3)
        self.project.save(
            {**self.project.read(), "stage": "plan", "planPath": "plans/p1", "plan": {"title": "登记"}}
        )
        self.save("b", {**self.scene, "title": "室外"})
        current = self.project.read()
        self.assertEqual(current["scene"]["title"], "室外")
        self.assertEqual(current["planScene"], self.scene)
        self.assertEqual(current["planSceneRef"], "a")
        self.project.save({**current, "stage": "plan", "planPath": "plans/p2"})
        self.assertEqual(self.project.read()["planSceneRef"], "b")
        self.assertNotIn("planScene", self.project.read())
        self.assertEqual(path.read_bytes(), first)
        with self.assertRaisesRegex(ValueError, "不可改写"):
            self.save("a", {**self.scene, "title": "覆盖"})

    def test_authoritative_view_and_missing_metadata(self):
        self.save("a", self.scene)
        snapshot = self.project.file("project.json")
        write_json(snapshot, {**self.project.read(), "scene": None})
        self.assertEqual(self.project.read()["scene"], self.scene)
        path = self.project.file("metadata", "a.json")
        document = json.loads(path.read_text("utf8"))
        write_json(path, {**document, "projectId": "other"})
        with self.assertRaises(ValueError):
            self.project.read()
        path.unlink()
        with self.assertRaisesRegex(ValueError, "缺少"):
            self.project.snapshot()

    def test_old_project_is_read_only_until_saved(self):
        old = {
            **self.project.snapshot(),
            "scenarioId": "legacy",
            "scene": self.scene,
            "planPath": "plans/old",
            "plan": {"title": "登记"},
        }
        write_json(self.project.file("project.json"), old)
        self.assertEqual(self.project.read(), old)
        self.assertFalse(self.project.file("metadata").exists())
        self.project.save(old)
        self.assertEqual(self.project.read()["sceneRef"], "legacy")
        self.assertIsNone(self.project.read()["planSceneRef"])
