import json
import tempfile
import unittest
from pathlib import Path

from .scenario import ScenePatch
from .storage import Project, Settings, write_json
from .tools import MetadataRequest, Plan, create_metadata, save_plan, update_metadata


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
            {
                **self.project.snapshot(),
                "scenarioId": revision,
                "sceneRef": revision,
                "scene": scene,
                "stage": "generate",
            }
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
            "sceneRef": None,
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

    def test_incremental_metadata_update_and_plan_scene_sync(self):
        created = create_metadata(
            self.project,
            MetadataRequest(
                title="东海对抗",
                missionGoal="蓝方编队摧毁红方目标",
                successCriteria=["探测红方目标", "命中红方目标"],
                deployment=[
                    dict(name="蓝方歼击机", side="blue", position="31.0,122.0", stationary=True, weapons="导弹x2"),
                    dict(name="红方目标舰", side="red", position="31.5,122.6", stationary=True),
                ],
                areas=[dict(name="任务区", kind="打击区", position="31.5,122.6", size="半径 30 km")],
            ),
        )
        first_ref = created["sceneRef"]
        updated = update_metadata(
            self.project,
            ScenePatch(
                upsertPlatforms=[
                    dict(
                        name="蓝方歼击机",
                        stationary=False,
                        route=[dict(lat=31.0, lon=122.0), dict(lat=31.3, lon=122.3), dict(lat=31.5, lon=122.6)],
                        engagement={"action": "打击", "targetName": "红方目标舰", "weapon": "导弹"},
                    )
                ],
                changeSummary="更新蓝方突防航线与攻击目标",
            ),
        )
        self.assertNotEqual(updated["sceneRef"], first_ref)
        self.assertEqual(updated["parentSceneRef"], first_ref)
        self.assertEqual(len(updated["scene"]["platforms"][0]["track"]), 3)
        self.assertEqual(updated["scene"]["platforms"][0]["engagement"]["targetName"], "红方目标舰")
        # Original metadata remains immutable
        self.assertTrue(self.project.scene_view(first_ref)["platforms"][0]["stationary"])

        planned = save_plan(
            self.project,
            Plan(
                title="第 1 轮突防方案",
                strategy="低空迂回打击",
                intent="迂回接近红方目标舰",
                constraints="保持隐蔽",
                tasks=[dict(name="突防打击", goal="命中目标舰", platform="蓝方歼击机")],
                sceneUpdates=ScenePatch(
                    upsertPlatforms=[
                        dict(
                            name="蓝方歼击机",
                            route=[dict(lat=31.0, lon=122.0), dict(lat=31.4, lon=122.1), dict(lat=31.5, lon=122.6)],
                        )
                    ],
                    changeSummary="规划后调整迂回点",
                ),
            ),
        )
        self.assertTrue(planned["sceneUpdated"])
        snap = self.project.read()
        self.assertEqual(snap["planSceneRef"], planned["sceneRef"])
        self.assertEqual(snap["initialSceneRef"], first_ref)
        self.assertEqual(snap["initialScene"]["platforms"][0]["stationary"], True)
        self.assertEqual(snap["scene"]["platforms"][0]["track"][1]["lat"], 31.4)
