import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .afsim_agent import draft_tools
from .authoring import Draft, load_sources
from .simulation import Run, simulate
from .storage import Project, Settings, configured

VIEW = {"title": "实验", "platforms": [], "areas": []}


class AuthoringTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = Project(Settings(self.root, {}), "local", "first")
        self.project.save(
            {
                **self.project.snapshot(),
                "sceneRef": "meta-authoring",
                "scene": VIEW,
                "planSceneRef": "meta-authoring",
                "planPath": "plans/p-test",
                "plan": {"title": "学习计划", "tasks": []},
                "stage": "plan",
            },
            pin_scene=True,
        )
        self.draft = Draft(self.project, self.root)

    def test_admin_checker_paths(self):
        with self.assertRaises(ValueError):
            configured("scenario_check.exe")
        wsl = "/mnt/c/bin/scenario_check.exe"
        expected = Path("C:/bin/scenario_check.exe")
        self.assertEqual(configured(wsl), expected if expected.is_absolute() else Path(wsl))

    async def test_nested_write_clone_edit_and_verification(self):
        d = self.draft
        d.write("scenario.txt", "include_once config/time/main.txt\n")
        d.write("config/time/main.txt", "end_time 7 sec\n")
        saved = await d.publish()
        self.assertEqual(saved["check"]["status"], "not_configured")
        self.assertFalse(self.project.read()["runs"])
        with self.assertRaises(ValueError):
            d.write("extra.txt", "test")
        ident = saved["scenarioId"]
        copy = Draft(self.project, self.root / "clone")
        copy.clone(ident)
        copy.edit("config/time/main.txt", "7 sec", "8 sec")
        new = await copy.publish()
        self.assertNotEqual(new["scenarioId"], ident)
        self.assertEqual(load_sources(self.project, ident)["config/time/main.txt"], "end_time 7 sec\n")
        other = Project(self.project.settings, "other", "first")
        with self.assertRaises(FileNotFoundError):
            load_sources(other, ident)
        self.project.file("scenarios", ident, "scenario.txt").write_text("end_time 1 sec")
        with self.assertRaisesRegex(ValueError, "摘要"):
            await simulate(self.project, Run(scenarioId=ident), lambda message: None)

    async def test_reject_paths_and_broken_includes(self):
        for name in (
            "../file.txt",
            "/file.txt",
            "a\\b.txt",
            "C:/file.txt",
            ".env",
            "test.py",
            "runs/file.txt",
            "project.json",
            "a/./b.txt",
            "x.txt:other.txt",
        ):
            with self.assertRaises(ValueError):
                self.draft.write(name, "bad")
        for text in ("include ../external.txt", "include missing.txt", "include_once scenario.txt"):
            self.draft.write("scenario.txt", text)
            with self.assertRaises(ValueError):
                await self.draft.publish()
        self.draft.write("scenario.txt", 'include_once "config/config.txt";\nend_time 5 sec\n')
        with self.assertRaisesRegex(ValueError, "第 1 行.*分号"):
            await self.draft.publish()
        self.assertEqual(self.project.read()["sceneRef"], "meta-authoring")
        self.assertIsNone(self.project.read()["scenarioId"])

    async def test_delegated_tools_serialize_publish_and_edits(self):
        tools = {t.name: t for t in draft_tools(self.draft, None)}
        self.draft.write("unused.txt", "unused")
        self.draft.remove("unused.txt")
        self.assertFalse((self.root / "unused.txt").exists())
        self.draft.write("scenario.txt", "end_time 5 sec")
        started, release = asyncio.Event(), asyncio.Event()

        async def checking(*args):
            started.set()
            await release.wait()
            return {"status": "passed"}

        with patch("deep_agent.authoring.check_inputs", checking):
            save = asyncio.create_task(tools["finish_project"].ainvoke({"summary": "计时工程"}))
            await asyncio.wait_for(started.wait(), 5)
            delete = asyncio.create_task(tools["remove_file"].ainvoke({"path": "scenario.txt"}))
            await asyncio.sleep(0)
            release.set()
            saved, removed = await asyncio.gather(save, delete)
        self.assertTrue(json.loads(saved)["ok"])
        self.assertFalse(json.loads(removed)["ok"])
        self.assertEqual(self.draft.read("scenario.txt"), "end_time 5 sec")

    async def test_failed_check_can_be_fixed(self):
        self.draft.write("scenario.txt", "end_time 3 sec")
        with patch(
            "deep_agent.authoring.check_inputs", return_value={"status": "failed", "log": "sample"}
        ):
            self.assertFalse((await self.draft.publish())["ok"])
        self.assertEqual(self.project.read()["sceneRef"], "meta-authoring")
        self.assertIsNone(self.project.read()["scenarioId"])
        self.draft.edit("scenario.txt", "3 sec", "4 sec")
        self.assertTrue((await self.draft.publish())["ok"])

    async def test_source_only_never_runs(self):
        for forbidden in (
            "file_path C:/external\nend_time 5 sec",
            "processor p WSF_SCRIPT_PROCESSOR\n on_initialize\n FileIO f = FileIO();\n end_on_initialize\nend_processor\nend_time 5 sec",
            "include_once config/t.txt\n# comment\nscript_variables\n string p = \"../secret.txt\";\nend_script_variables\nend_time 5 sec",
        ):
            draft = Draft(self.project, self.root / f"bad-{abs(hash(forbidden))}")
            draft.write("scenario.txt", forbidden)
            if "config/t.txt" in forbidden:
                draft.write("config/t.txt", "# ok\n")
            with patch("deep_agent.authoring.check_inputs") as checker:
                result = await draft.publish()
                checker.assert_not_called()
            self.assertEqual(result["check"]["status"], "source_only")
            self.assertEqual(result["sceneRef"], "meta-authoring")
            self.assertEqual(self.project.read()["scene"], VIEW)
            with self.assertRaisesRegex(ValueError, "仅保存源码"):
                await simulate(self.project, Run(scenarioId=result["scenarioId"]), lambda message: None)

    async def test_tactical_wsf_with_script_processor_is_eligible(self):
        draft = Draft(self.project, self.root / "tactical")
        draft.write(
            "scenario.txt",
            "include_once platforms/fighter.txt\ninclude_once config/run.txt\n",
        )
        draft.write(
            "platforms/fighter.txt",
            "\n".join(
                [
                    "platform_type BLUE_FIGHTER WSF_PLATFORM",
                    "   side blue",
                    "   mover WSF_AIR_MOVER",
                    "   end_mover",
                    "   processor tactics WSF_SCRIPT_PROCESSOR",
                    "      update_interval 5 sec",
                    "      on_update",
                    '         writeln("TACTIC_TICK ", TIME_NOW);',
                    "      end_on_update",
                    "   end_processor",
                    "end_platform_type",
                    "platform blue_1 BLUE_FIGHTER",
                    "   position 31:00:00n 122:00:00e altitude 8000 m msl",
                    "end_platform",
                ]
            ),
        )
        draft.write(
            "config/run.txt",
            "event_output\n   file events.evt\n   enable all\nend_event_output\nend_time 10 min\n",
        )
        with patch("deep_agent.authoring.check_inputs", return_value={"status": "passed"}) as checker:
            result = await draft.publish("战术脚本测试")
            checker.assert_called_once()
        self.assertTrue(result["ok"])
        self.assertEqual(result["endTimeSeconds"], 600)
        self.assertEqual(result["check"]["status"], "passed")

    async def test_publish_requires_plan_for_current_metadata(self):
        previous = self.project.snapshot()
        self.project.save(
            {
                **previous,
                "sceneRef": "meta-next",
                "scene": {**VIEW, "title": "新态势"},
                "stage": "generate",
            }
        )
        draft = Draft(self.project, self.root / "unplanned")
        draft.write("scenario.txt", "end_time 5 sec")
        with self.assertRaisesRegex(ValueError, "基于当前场景元数据完成规划"):
            await draft.publish()

    async def test_metadata_alignment_requires_platforms_routes_and_zones(self):
        rich_scene = {
            "title": "对齐测试",
            "platforms": [
                {
                    "name": "blue_1",
                    "side": "blue",
                    "archetype": "air",
                    "lat": 30.0,
                    "lon": 122.0,
                    "alt_m": 5000,
                    "speed": 200,
                    "stationary": False,
                    "track": [{"lat": 30.0, "lon": 122.0, "alt_m": 5000}, {"lat": 30.2, "lon": 122.2, "alt_m": 5000}],
                },
                {
                    "name": "red_ship",
                    "side": "red",
                    "archetype": "ship",
                    "lat": 30.35,
                    "lon": 122.35,
                    "alt_m": 0,
                    "speed": 0,
                    "stationary": True,
                    "track": [],
                },
            ],
            "areas": [{"name": "巡逻区", "kind": "巡逻区", "shape": "圆形", "size": "半径 25 km"}],
        }
        self.project.save(
            {
                **self.project.snapshot(),
                "sceneRef": "meta-aligned",
                "scene": rich_scene,
                "planSceneRef": "meta-aligned",
                "planPath": "plans/p-aligned",
                "plan": {"title": "对齐计划", "tasks": []},
                "stage": "plan",
            },
            pin_scene=True,
        )
        draft = Draft(self.project, self.root / "aligned")
        draft.write("scenario.txt", "end_time 60 sec\nplatform blue_1 WSF_PLATFORM\nend_platform\n")
        with patch("deep_agent.authoring.check_inputs") as checker:
            res = await draft.publish()
            checker.assert_not_called()
        self.assertFalse(res["ok"])
        self.assertIn("red_ship", res["error"])
        self.assertIn("route", res["error"])
        self.assertIn("zone", res["error"])

        draft.write(
            "scenario.txt",
            "include_once zones/zones.txt\ninclude_once deploy.txt\nend_time 60 sec\n",
        )
        draft.write(
            "zones/zones.txt",
            "zone patrol_zone\n   circular\n   position 30:21:00n 122:21:00e\n   maximum_radius 25 km\nend_zone\n",
        )
        draft.write(
            "deploy.txt",
            "\n".join(
                [
                    "platform blue_1 WSF_PLATFORM",
                    "   side blue",
                    "   route",
                    "      position 30:00:00n 122:00:00e altitude 5000 m msl",
                    "         speed 389 kts",
                    "      position 30:12:00n 122:12:00e altitude 5000 m msl",
                    "         speed 389 kts",
                    "   end_route",
                    "end_platform",
                    "platform red_ship WSF_PLATFORM",
                    "   side red",
                    "   position 30:21:00n 122:21:00e altitude 0 m msl",
                    "end_platform",
                ]
            ),
        )
        with patch("deep_agent.authoring.check_inputs", return_value={"status": "passed"}) as checker:
            ok_res = await draft.publish("对齐通过")
            checker.assert_called_once()
        self.assertTrue(ok_res["ok"])
        self.assertEqual(ok_res["alignment"]["zonesFound"], 1)
        self.assertEqual(ok_res["alignment"]["routesFound"], 1)
        self.assertEqual(ok_res["alignment"]["platformsFound"], 2)
