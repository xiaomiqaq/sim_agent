import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .sampling import LessonRequest, create_lesson, sampling_result, verify_lesson
from .storage import Project, Settings


class SamplingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Project(Settings(Path(temp.name), {}), "local", "synthetic")
        self.schedule = dict(
            ok=True,
            transport="demo",
            tool="plan_sampling",
            durationSeconds=61,
            sampleCount=6,
            intervalSeconds=10,
        )
        planner = patch("deep_agent.sampling.query", return_value=self.schedule)
        planner.start()
        self.addCleanup(planner.stop)

    async def test_preview_and_save(self):
        preview = await create_lesson(self.project, LessonRequest())
        self.assertFalse(preview["persisted"])
        self.assertEqual(preview["check"]["status"], "not_configured")
        self.assertFalse(self.project.path.exists())
        saved = await create_lesson(self.project, LessonRequest(save=True))
        self.assertEqual(preview["inputSha256"], saved["inputSha256"])
        data = self.project.read()
        self.assertEqual(data["planSceneRef"], saved["scenarioId"])
        self.assertFalse(data["runs"])
        schedule, files, plan_path, plan = verify_lesson(self.project, saved["scenarioId"])
        self.assertEqual(schedule, self.schedule)
        self.assertEqual(plan_path, data["planPath"])
        self.assertEqual(plan, data["plan"])
        self.assertEqual(len(files), 4)
        self.assertIn("update_interval 10 sec", files["platforms/station.txt"])
        self.project.file("scenarios", saved["scenarioId"], "scenario.txt").write_text("changed")
        with self.assertRaisesRegex(ValueError, "不一致"):
            verify_lesson(self.project, saved["scenarioId"])

    async def test_failed_check_does_not_save(self):
        wrong = self.project.settings.root / "mission.exe"
        wrong.touch()
        self.project.settings.env["AFSIM_SCENARIO_CHECK_EXE"] = str(wrong)
        with self.assertRaisesRegex(ValueError, "scenario_check.exe"):
            await create_lesson(self.project, LessonRequest(save=True))
        with patch("deep_agent.sampling.check_inputs", return_value={"status": "failed", "exitCode": 1}):
            result = await create_lesson(self.project, LessonRequest(save=True))
        self.assertFalse(result["ok"])
        self.assertFalse(self.project.path.exists())

    def test_synthetic_log_evidence(self):
        lines = [f"STUDY_SAMPLE {n}" for n in range(10, 61, 10)]
        self.assertEqual(sampling_result(self.schedule, lines)["status"], "met")
        self.assertEqual(sampling_result(self.schedule, lines[1:])["status"], "not_met")
        self.assertEqual(sampling_result(self.schedule, [])["status"], "unknown")
