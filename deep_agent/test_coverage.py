import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .afsim_agent import draft_tools
from .authoring import Draft
from .coverage import CoverageAdapter, CoverageRequest, read_coverage, requests_coverage
from .simulation import Run, extract_error_detail, simulate
from .storage import Project, Settings, configured

PARAMS = dict(
    platform="survey-1",
    sensor="radar",
    center_latitude=0.0,
    center_longitude=0.2,
    length_km=40,
    width_km=40,
    sample_height_m=100,
    stop_sec=540,
)
ZONE_PARAMS = dict(
    platform="survey-1",
    sensor="radar",
    zone="survey_area",
    sample_height_m=100,
    stop_sec=540,
)

REAL_C100217_WSF = """
zone survey_area
   polygonal
   lat_lon
   point 30:00:00n 122:00:00e
   point 30:00:00n 122:24:00e
   point 30:24:00n 122:24:00e
   point 30:24:00n 122:00:00e
end_zone

sensor RECON_SENSOR WSF_RADAR_SENSOR
   on
   reports_location
   ignore_same_side
   maximum_range 25 km
   azimuth_field_of_view -180 deg 180 deg
   elevation_field_of_view -90 deg 90 deg
   one_m2_detect_range 20 km
   transmitter
      frequency 1 ghz
      power 1 kw
   end_transmitter
   frame_time 1 s
end_sensor

platform_type SURVEY_UAV WSF_PLATFORM
   side blue
   mover WSF_AIR_MOVER
   end_mover
   sensor radar RECON_SENSOR
      on
   end_sensor
end_platform_type

platform survey-1 SURVEY_UAV
   route
      position 30:03:00n 122:03:00e altitude 5000 m msl
         speed 150 m/s
      position 30:21:00n 122:21:00e altitude 5000 m msl
         speed 150 m/s
   end_route
end_platform

end_time 300 sec
"""


class CoverageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {"AFSIM_WINDOWS_RUN_DIR": str(self.root / "stage")}
        self.project = Project(Settings(self.root, self.env), "local", "coverage")
        self.project.save(
            {
                **self.project.snapshot(),
                "sceneRef": "synthetic",
                "scene": {"title": "Coverage", "platforms": [], "areas": []},
                "planSceneRef": "synthetic",
                "planPath": "plans/test",
                "plan": {"title": "Test", "tasks": []},
            },
            pin_scene=True,
        )
        self.draft = Draft(self.project, self.root / "draft")
        self.tools = {tool.name: tool for tool in draft_tools(self.draft, None)}

    async def call(self, name, **args):
        return json.loads(await self.tools[name].ainvoke(args))

    async def test_configure_rectangle_and_zone_modes(self):
        self.draft.write("scenario.txt", "# sensor_coverage\nend_time 540 sec\n")
        self.assertFalse(requests_coverage(self.draft.files))
        self.assertTrue((await self.call("configure_sensor_coverage", **PARAMS))["ok"])
        self.assertIn("latitude_interval 0.005 deg", self.draft.read("scenario.txt"))
        self.assertFalse((await self.call("configure_sensor_coverage", **PARAMS))["ok"])

        d2 = Draft(self.project, self.root / "draft-zone")
        t2 = {tool.name: tool for tool in draft_tools(d2, None)}
        d2.write("scenario.txt", "end_time 540 sec\n")
        res = json.loads(await t2["configure_sensor_coverage"].ainvoke(ZONE_PARAMS))
        self.assertTrue(res["ok"])
        self.assertIn("zone survey_area", d2.read("scenario.txt"))

        for bad in (
            {"sensor": "foo\nend_sensor_coverage"},
            {"output": "a"},
            {"latitude_interval_deg": 0},
            {"zone": "survey_area"},
        ):
            with self.assertRaises(ValueError):
                CoverageRequest(**{**PARAMS, **bad})
        with self.assertRaises(ValueError):
            CoverageRequest(platform="p", sensor="s", sample_height_m=100)

    def test_adapter_schema_and_single_block_validation(self):
        adapter = CoverageAdapter()
        schema = adapter.input_schema()
        self.assertIn("zone", schema["properties"])
        self.assertIn("center_latitude", schema["properties"])
        self.assertIsNone(adapter.validate_project({"scenario.txt": "sensor_coverage\nend_sensor_coverage\n"}, {}))
        err = adapter.validate_project(
            {"scenario.txt": "sensor_coverage\nend_sensor_coverage\nsensor_coverage\nend_sensor_coverage\n"},
            {},
        )
        self.assertIsNotNone(err)
        self.assertIn("2 个", err)

    async def test_zero_exit_without_report_is_failure(self):
        exe = self.root / "mission.exe"
        exe.touch()
        self.env["AFSIM_MISSION_EXE"] = str(exe)
        self.draft.write("scenario.txt", "end_time 540 sec\n")
        await self.call("configure_sensor_coverage", **PARAMS)
        published = await self.call("finish_project")

        async def empty_run(command, folder, prefix, timeout):
            (folder / "stdout.log").touch()
            return 0

        with patch("deep_agent.simulation.execute", empty_run):
            record = await self.call("run_simulation", scenarioId=published["scenarioId"])
        self.assertEqual(record.get("status"), "failed", record)
        self.assertIn("coverage.json", record["error"])

    def test_bad_report_and_csv_consistency(self):
        (self.root / "coverage.csv").touch()
        (self.root / "coverage.json").write_text('{"status":"failed"}')
        with self.assertRaises(ValueError):
            read_coverage(self.root)

        report = dict(
            status="succeeded",
            platform="survey-1",
            sensor="radar",
            sample_count=1,
            grid_points=4,
            start_time_sec=0,
            stop_time_sec=0,
            last_sample_time_sec=0,
            update_interval_sec=1,
            instantaneous_coverage=0,
            cumulative_coverage=0,
            time_average_coverage=0,
            first_coverage_time_sec=-1,
        )
        (self.root / "coverage.json").write_text(json.dumps(report))
        header = "time_sec,instantaneous_coverage,cumulative_coverage,time_average_coverage,first_coverage_time_sec\n"
        for rows in ("", "0,0,0,0,-1\n0,0,0,0,-1\n", "0,0,0.4,0,-1\n"):
            (self.root / "coverage.csv").write_text(header + rows)
            with self.assertRaises(ValueError):
                read_coverage(self.root)

    async def test_error_detail_extraction_attached_on_mission_failure(self):
        sample_log = (
            "Loading simulation input.\n"
            "***** FATAL: Could not process input files.\n"
            "    ***** ERROR: Unknown command: lat_lon_position\n"
            "             'scenario/scenario.txt', line 23, near column 20\n"
        )
        detail = extract_error_detail(sample_log)
        self.assertIn("lat_lon_position", detail)
        self.assertIn("line 23", detail)

        exe = self.root / "mission.exe"
        exe.touch()
        self.env["AFSIM_MISSION_EXE"] = str(exe)
        self.draft.write("scenario.txt", "end_time 60 sec\n")
        published = await self.call("finish_project")

        async def failing_run(command, folder, prefix, timeout):
            (folder / "stdout.log").write_text(sample_log, encoding="utf8")
            return 1

        with patch("deep_agent.simulation.execute", failing_run):
            record = await simulate(self.project, Run(scenarioId=published["scenarioId"]), lambda _m: None)
        self.assertEqual(record["status"], "failed")
        self.assertIn("lat_lon_position", record["error"])
        self.assertIn("line 23", record["errorDetail"])

    async def test_real_c100217_mission(self):
        real_settings = Settings.load()
        raw_exe = real_settings.get("AFSIM_MISSION_EXE")
        mission_exe = Path(configured(raw_exe)) if raw_exe else None
        if not mission_exe or not mission_exe.is_file():
            self.skipTest("AFSIM_MISSION_EXE not configured")
        dll = mission_exe.parent / "wsf_plugins" / "C100217.dll"
        if not dll.is_file():
            self.skipTest("C100217.dll not installed in bin/wsf_plugins")

        self.env["AFSIM_MISSION_EXE"] = str(mission_exe)
        self.draft.write("scenario.txt", REAL_C100217_WSF)
        res = await self.call(
            "configure_sensor_coverage",
            platform="survey-1",
            sensor="radar",
            zone="survey_area",
            sample_height_m=100,
            stop_sec=300,
            latitude_interval_deg=0.05,
            longitude_interval_deg=0.05,
        )
        self.assertTrue(res["ok"], res)
        published = await self.call("finish_project")
        self.assertTrue(published["ok"], published)
        record = await self.call("run_simulation", scenarioId=published["scenarioId"])
        self.assertEqual(record.get("status"), "succeeded", record)
        stdout_text = (self.project.workspace / record["stdoutPath"]).read_text("utf8", errors="replace")
        self.assertIn("C100217.dll", stdout_text)
        cov = record["summary"]["coverage"]
        self.assertEqual(cov["zone"], "survey_area")
        self.assertGreater(cov["grid_points"], 0)
        self.assertGreater(cov["cumulative_coverage"], 0.0)
        self.assertEqual(cov["sample_count"], 301)
        self.assertTrue(record.get("coveragePath"))
        self.assertTrue(record.get("coverageCsvPath"))

    async def test_deferred_iterations_record_only_one_round_for_internal_retries(self):
        from .simulation import commit_iteration

        exe = self.root / "mission.exe"
        exe.touch()
        self.env["AFSIM_MISSION_EXE"] = str(exe)
        self.draft.write("scenario.txt", "end_time 60 sec\n")
        published = await self.call("finish_project")
        box = {
            "draft": self.draft,
            "new_draft": None,
            "receipt": published,
            "last_run": None,
            "last_strategy": "",
            "defer_iteration": True,
            "runs": 0,
        }
        tools = {t.name: t for t in draft_tools(box, None)}
        codes = [1, 1, 0]

        async def scripted_run(command, folder, prefix, timeout):
            code = codes.pop(0)
            (folder / "stdout.log").write_text("WSF Version: 2.9.0\n", encoding="utf8")
            return code

        with patch("deep_agent.simulation.execute", scripted_run):
            await tools["run_simulation"].ainvoke({"scenarioId": published["scenarioId"], "strategy": "s1"})
            await tools["run_simulation"].ainvoke({"scenarioId": published["scenarioId"], "strategy": "s1"})
            await tools["run_simulation"].ainvoke({"scenarioId": published["scenarioId"], "strategy": "s1"})

        snap = self.project.snapshot()
        self.assertEqual(len(snap["runs"]), 3)
        self.assertEqual(len(snap["iterations"]), 0)

        commit_iteration(self.project, box["last_run"], strategy="s1", attempts=box["runs"])
        snap_after = self.project.snapshot()
        self.assertEqual(len(snap_after["runs"]), 3)
        self.assertEqual(len(snap_after["iterations"]), 1)
        self.assertEqual(snap_after["iterations"][0]["round"], 1)
        self.assertEqual(snap_after["iterations"][0]["attempts"], 3)
        self.assertEqual(snap_after["iterations"][0]["status"], "succeeded")
