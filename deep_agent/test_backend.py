"""Tests require only the locked Python environment. Never contact a real model."""

import asyncio
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient
from pydantic import ValidationError

from .api import create_app
from .scenario import Generate, render
from .simulation import Run, execute, parse_events, render_wsf
from .storage import Project, Settings, dump
from .tools import Entry, Plan, Search, knowledge, save_plan


class BackendTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.export = self.root / "export"
        self.export.mkdir()
        self.settings = Settings(self.root, {"AFSIM_PLAN_OUTPUT_DIR": str(self.export)})
        self.project = Project(self.settings, "local", "demo")
        template = self.project.workspace / "templates" / "测试223"
        (template / "TrackLines").mkdir(parents=True)
        (template / "models.xml").write_text(
            "<root><场景信息><动目标><名称>示例</名称><轨迹文件地址/></动目标></场景信息></root>", "utf8"
        )
        (template / "TrackLines" / "绥中测试.xml").write_text(
            "<TrackLine><Info><keyPoints/></Info></TrackLine>", "utf8"
        )
        (template / "aiopara.json").write_text("{}", "utf8")

    def test_independent_backend(self):
        source = Path(__file__).resolve().parent
        target = self.root / "deep_agent"
        target.mkdir()
        for file in source.glob("*.py"):
            if file.name not in ("test_backend.py", "fixture_host.py"):
                shutil.copy(file, target)
        (target / "resources").mkdir()
        for file in ("prompt.md", "SKILL.md"):
            shutil.copy(source / "resources" / file, target / "resources")
        env = {
            k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")
        }
        env["PATH"] = str(self.root)
        probe = """
import shutil
from pathlib import Path
from fastapi.testclient import TestClient
from deep_agent.api import create_app
assert not shutil.which("node") and not Path("server").exists()
with TestClient(create_app()) as client:
    assert client.get("/healthz").json()["runtime"] == "python-deepagents"
    assert client.get("/agui/%2Fafsim%23agent").json()["humanInTheLoop"]["interrupts"]
    assert Path("deep_agent/data/.deep-agent/graph.sqlite").is_file()
"""
        result = subprocess.run(
            [sys.executable, "-c", probe], cwd=self.root, env=env, timeout=45, capture_output=True
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_preview_and_xml(self):
        scene = Generate(
            title="测试",
            deployment=[
                dict(name="标记<&", side="white", route=[dict(lat=1, lon=2), dict(lat=2, lon=3)]),
                dict(name="静止", side="white", position="1,2", stationary=True),
                dict(name="移动", side="white", position="1,2", targetArea="B"),
            ],
            areas=[
                dict(name="A", kind="测试", position="4,5"),
                dict(name="B", kind="测试", position="6,7"),
            ],
        )
        preview = render(self.project, scene, False)
        self.assertFalse(self.project.path.exists())
        saved = render(self.project, scene, True)
        self.assertEqual(saved["scene"], preview["scene"])
        platforms = saved["scene"]["platforms"]
        self.assertEqual(platforms[-1]["track"][-1]["lat"], 6)
        self.assertEqual(platforms[1]["track"], [])
        output = self.project.workspace / saved["scenarioPath"]
        models = ET.parse(output / "models.xml").findall(".//动目标")
        self.assertEqual(models[0].findtext("名称"), "标记<&")
        for p in models:
            ET.parse(output / p.findtext("轨迹文件地址"))
        self.assertEqual(len(render_wsf(platforms, 100)), 4)
        self.assertTrue((output / "aiopara.json").exists())

    def test_unsafe_paths_and_invalid_routes(self):
        with self.assertRaises(ValidationError):
            Run(scenarioId="../invalid")
        with self.assertRaises(ValidationError):
            Run(scenarioId="valid", output="arbitrary")
        with self.assertRaises(ValueError):
            Project(self.settings, "local", "..")
        with self.assertRaisesRegex(ValueError, "重合"):
            render(
                self.project,
                Generate(
                    title="x",
                    areas=[],
                    deployment=[
                        dict(
                            name="test",
                            side="white",
                            route=[dict(lat=0, lon=0), dict(lat=0.00001, lon=0)],
                        )
                    ],
                ),
                True,
            )
        self.assertFalse(self.project.path.exists())

    def test_versions_export_and_corrupt_snapshot(self):
        plan = Plan(title="甲", intent="", constraints="", tasks=[])
        a = save_plan(self.project, plan)
        plan.title = "乙"
        b = save_plan(self.project, plan)
        self.assertNotEqual(a["planPath"], b["planPath"])
        self.assertIn("甲", (Path(a["exportPath"]) / "plan.md").read_text("utf8"))
        snapshot = self.project.file("project.json")
        snapshot.write_text("corrupt", encoding="utf8")
        with self.assertRaises(ValueError):
            save_plan(self.project, plan)
        self.assertEqual(snapshot.read_text("utf8"), "corrupt")

    def test_knowledge_isolation(self):
        knowledge(self.project, Entry(name="synthetic", platformType="marker", lat=1, lon=1))
        self.assertEqual(len(knowledge(Project(self.settings, "local", "other"), Search())), 1)
        self.assertEqual(knowledge(Project(self.settings, "another", "demo"), Search()), [])

    def test_parser_and_timeout(self):
        events = parse_events(["0 SIMULATION_STARTING", "2 SENSOR_TRACK_INITIATED a b", "ignored"])
        self.assertEqual(events["summary"]["totalEvents"], 2)
        self.assertEqual(events["events"][1]["target"], "b")
        with self.assertRaises(TimeoutError):
            asyncio.run(
                execute([sys.executable, "-c", "import time; time.sleep(20)"], self.root, "", 0.15)
            )

    def test_auth_and_missing_key(self):
        self.settings.env["B4_INTERNAL_TOKEN"] = "fixture"
        with TestClient(create_app(self.settings)) as client:
            url = "/agui/%2Fafsim%23agent"
            self.assertEqual(client.get(url).status_code, 401)
            headers = {"x-internal-token": "fixture", "x-b4-visitor": "v-aaaaaaaa"}
            payload = dict(threadId="demo", runId="a", messages=[dict(role="user", content="test")])
            r = client.post(url, headers=headers, json=payload)
            self.assertIn("RUN_ERROR", r.text)
            self.assertIn("OPENAI_API_KEY", r.text)
            self.assertEqual(client.get("/threads/demo", headers=headers).status_code, 200)
            headers["x-b4-visitor"] = "v-bbbbbbbb"
            self.assertEqual(client.get("/threads/demo", headers=headers).status_code, 404)

    def test_legacy_approval_import(self):
        # An interrupted route from the JSON-encoded B4 0.15.8 SQLite stores.
        meta = {"route": "/afsim#agent", "b4:access": {"ownerId": "local"}}
        self.settings.env.update(OPENAI_BASE_URL="http://127.0.0.1:1/v1")
        legacy = self.root / ".b4"
        legacy.mkdir()
        db = sqlite3.connect(legacy / "threads.sqlite")
        db.execute("CREATE TABLE threads (thread_id, metadata, status)")
        db.execute("INSERT INTO threads VALUES ('demo',?,'interrupted')", (dump(meta),))
        db.commit()
        db.close()
        db = sqlite3.connect(legacy / "checkpoints.sqlite")
        db.execute("CREATE TABLE checkpoints(thread_id,checkpoint_ns,checkpoint_id,checkpoint)")
        db.execute("CREATE TABLE writes(thread_id,checkpoint_ns,checkpoint_id,channel,value)")
        call = dict(id="call_1", name="runScenario", args={"scenarioId": "demo"})
        messages = [
            {"id": ["HumanMessage"], "kwargs": {"content": "test"}},
            {"id": ["AIMessage"], "kwargs": {"content": "", "tool_calls": [call]}},
        ]
        db.execute(
            "INSERT INTO checkpoints VALUES ('demo','','1',?)",
            (dump({"channel_values": {"messages": messages}}),),
        )
        db.execute(
            "INSERT INTO writes VALUES ('demo','','1','__interrupt__',?)",
            (dump([{"value": {"interruptId": "approve", "toolCallId": "call_1"}}]),),
        )
        db.commit()
        db.close()
        with TestClient(create_app(self.settings)) as client:
            state = client.get("/threads/demo/state").json()
            self.assertEqual(state["next"], ["__interrupt__"])
            events = client.get("/threads/demo/events").json()["events"]
            self.assertEqual(events[-1]["outcome"]["interrupts"][0]["id"], "approve")
            r = client.post(
                "/agui/%2Fafsim%23agent",
                json=dict(
                    threadId="demo",
                    runId="a",
                    resume=[dict(interruptId="other", status="resolved", payload="once")],
                ),
            )
            self.assertEqual(r.status_code, 409)
            self.assertFalse(self.project.path.exists())
