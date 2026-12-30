import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .afsim_agent import draft_tools
from .authoring import Draft
from .coverage import CoverageRequest, read_coverage, requests_coverage
from .storage import Project, Settings

PARAMS = dict(
    platform="survey-1", sensor="radar", center_latitude=0.0, center_longitude=0.2,
    length_km=40, width_km=40, sample_height_m=100, stop_sec=540,
)


class CoverageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {"AFSIM_WINDOWS_RUN_DIR": str(self.root / "stage")}
        self.project = Project(Settings(self.root, self.env), "local", "coverage")
        self.project.save({
            **self.project.snapshot(), "sceneRef": "synthetic", "scene": {"title": "Coverage"},
            "planSceneRef": "synthetic", "planPath": "plans/test", "plan": {"title": "Test"},
        }, pin_scene=True)
        self.draft = Draft(self.project, self.root / "draft")
        self.tools = {tool.name: tool for tool in draft_tools(self.draft, None)}

    async def call(self, name, **args):
        return json.loads(await self.tools[name].ainvoke(args))

    async def test_configure(self):
        self.draft.write("scenario.txt", "# sensor_coverage\nend_time 540 sec")
        self.assertFalse(requests_coverage(self.draft.files))
        self.assertTrue((await self.call("configure_sensor_coverage", **PARAMS))["ok"])
        self.assertIn("latitude_interval 0.005 deg", self.draft.read("scenario.txt"))
        self.assertFalse((await self.call("configure_sensor_coverage", **PARAMS))["ok"])
        for bad in ({"sensor": "foo\nend_sensor_coverage"}, {"output": "a"}, {"latitude_interval_deg": 0}):
            with self.assertRaises(ValueError):
                CoverageRequest(**{**PARAMS, **bad})

    async def test_zero_exit_without_report_is_failure(self):
        exe = self.root / "mission.exe"
        exe.touch()
        self.env["AFSIM_MISSION_EXE"] = str(exe)
        self.draft.write("scenario.txt", "end_time 540 sec")
        await self.call("configure_sensor_coverage", **PARAMS)
        published = await self.call("finish_project")

        async def empty_run(command, folder, prefix, timeout):
            (folder / "stdout.log").touch()
            return 0

        with patch("deep_agent.simulation.execute", empty_run):
            record = await self.call("run_simulation", scenarioId=published["scenarioId"])
        self.assertEqual(record.get("status"), "failed", record)
        self.assertIn("coverage.json", record["error"])

    def test_bad_report(self):
        (self.root / "coverage.csv").touch()
        (self.root / "coverage.json").write_text('{"status":"failed"}')
        with self.assertRaises(ValueError):
            read_coverage(self.root)

    def test_csv_must_match_final_sample(self):
        report = dict(
            status="succeeded", platform="survey-1", sensor="radar", sample_count=1,
            grid_points=4, start_time_sec=0, stop_time_sec=0, last_sample_time_sec=0,
            update_interval_sec=1, instantaneous_coverage=0, cumulative_coverage=0,
            time_average_coverage=0, first_coverage_time_sec=-1,
        )
        (self.root / "coverage.json").write_text(json.dumps(report))
        header = "time_sec,instantaneous_coverage,cumulative_coverage,time_average_coverage,first_coverage_time_sec\n"
        for rows in ("", "0,0,0,0,-1\n0,0,0,0,-1\n", "0,0,0.4,0,-1\n"):
            (self.root / "coverage.csv").write_text(header + rows)
            with self.assertRaises(ValueError):
                read_coverage(self.root)

    @unittest.skipUnless(os.getenv("C100217_TEST_ROOT"), "requires C100217 and AFSIM 2.9")
    async def test_real_mission(self):
        plugin = Path(os.environ["C100217_TEST_ROOT"]).resolve()
        runtime = plugin.parents[1] / "afsim_runtime_2.9.0/bin"
        self.env.update(AFSIM_SCENARIO_CHECK_EXE=str(runtime / "scenario_check.exe"),
                        AFSIM_MISSION_EXE=str(runtime / "mission.exe"))
        example = (plugin / "coverage_auto.txt").read_text("utf8")
        self.draft.write("scenario.txt", example.split("sensor_coverage")[0] + "end_time 540 sec\n")
        with patch.dict(os.environ, WSF_PLUGIN_PATH=str(plugin / "build/Release")):
            await self.call("configure_sensor_coverage", **PARAMS)
            published = await self.call("finish_project")
            self.assertTrue(published["ok"], published)
            record = await self.call("run_simulation", scenarioId=published["scenarioId"])
        self.assertEqual(record.get("status"), "succeeded", record)
        report = record["summary"]["coverage"]
        self.assertEqual(report["sample_count"], 541)
        self.assertAlmostEqual(report["cumulative_coverage"], 0.59722, places=4)
        self.assertEqual(self.project.snapshot()["iterations"][0]["summary"]["coverage"], report)
