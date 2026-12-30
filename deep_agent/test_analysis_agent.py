import tempfile
import unittest
from pathlib import Path

from .analysis_agent import KeyMetric, ObjectiveAssessment, SaveAnalysisInput, save_run_analysis
from .simulation import parse_events, read_run_log
from .storage import Project, Settings


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = Project(Settings(self.root, {}), "local", "analysis-demo")

    def test_rich_event_parsing(self):
        lines = [
            "0.0 SIMULATION_STARTING",
            "1.0 PLATFORM_ADDED blue_1",
            "1.0 PLATFORM_ADDED red_1",
            "15.5 SENSOR_TRACK_INITIATED blue_1 red_1",
            "30.0 WEAPON_FIRED blue_missile_1 red_1",
            "45.2 WEAPON_HIT blue_missile_1 red_1",
            "45.2 PLATFORM_KILLED red_1",
            "60.0 SIMULATION_COMPLETE",
            "60.0 PLATFORM_DELETED blue_1",
        ]
        parsed = parse_events(lines)
        summary = parsed["summary"]
        self.assertEqual(summary["detections"], 1)
        self.assertEqual(summary["weaponFired"], 1)
        self.assertEqual(summary["weaponHits"], 1)
        self.assertEqual(summary["weaponMisses"], 0)
        self.assertEqual(summary["platformsLost"], 1)
        self.assertEqual(summary["lostPlatforms"], ["red_1"])
        self.assertEqual(summary["simulationDuration"], 60.0)

    def test_save_analysis_and_read_run_logs(self):
        run_dir = self.project.file("scenarios", "wsf-1", "runs", "r1")
        run_dir.mkdir(parents=True)
        (run_dir / "stdout.log").write_text("WSF Version: 2.9.0\nTACTIC_HIT red_1\n", encoding="utf8")
        (run_dir / "stderr.log").write_text("", encoding="utf8")
        (run_dir / "events.evt").write_text("10.0 WEAPON_MISSED m1 red_1\n", encoding="utf8")
        rel = self.project.relative(run_dir)
        self.project.save(
            {
                **self.project.snapshot(),
                "runs": [
                    {
                        "runId": "run-1",
                        "scenarioId": "wsf-1",
                        "status": "succeeded",
                        "projectEntryPath": rel + "/scenario.txt",
                        "stdoutPath": rel + "/stdout.log",
                        "stderrPath": rel + "/stderr.log",
                        "summary": {"summary": {"weaponHits": 0, "weaponMisses": 1}},
                    }
                ],
                "iterations": [
                    {
                        "round": 1,
                        "strategy": "直飞突防",
                        "runId": "run-1",
                        "status": "succeeded",
                        "exitCode": 0,
                        "durationMs": 500,
                        "summary": {"weaponHits": 0, "weaponMisses": 1},
                        "objectives": None,
                        "createdAt": "2026-12-29T00:00:00Z",
                    }
                ],
            }
        )
        log = read_run_log(self.project, "run-1", stream="stdout", query="TACTIC")
        self.assertTrue(log["available"])
        self.assertEqual(log["matchedLines"], 1)
        self.assertIn("TACTIC_HIT", log["lines"][0])

        saved = save_run_analysis(
            self.project,
            SaveAnalysisInput(
                runId="run-1",
                verdict="not_met",
                analysisSummary="导弹脱靶，未能摧毁红方目标。",
                failureReason="高空直飞导致交战距离过远，导弹末端能量不足。",
                advice="下一轮改用低空侧翼迂回航线并缩短发射距离至 35 km 内。",
                shouldIterate=True,
                keyMetrics=[
                    KeyMetric(label="武器命中", value="0 / 1", target=">= 1 命中", status="not_met"),
                ],
                objectives=[
                    ObjectiveAssessment(
                        goal="摧毁红方目标",
                        status="not_met",
                        detail="记录到 1 次脱靶，0 次命中",
                        evidence="events.evt:1 WEAPON_MISSED m1 red_1",
                    )
                ],
            ),
        )
        self.assertTrue(saved["ok"])
        self.assertTrue(saved["shouldIterate"])
        self.assertEqual(saved["keyMetrics"][0]["label"], "武器命中")
        stored = self.project.read()["iterations"][0]
        self.assertEqual(stored["verdict"], "not_met")
        self.assertEqual(stored["keyMetrics"][0]["value"], "0 / 1")
        self.assertIn("迂回", stored["advice"])
        self.assertEqual(stored["objectives"][0]["evidence"], "events.evt:1 WEAPON_MISSED m1 red_1")
