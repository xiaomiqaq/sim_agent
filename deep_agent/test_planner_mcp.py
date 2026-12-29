import asyncio
import socket
import tempfile
import unittest
from pathlib import Path

import uvicorn

from .planner_mcp import (
    SamplingRequest,
    _check_local_schema,
    discover_planner,
    endpoint,
    invoke_planner,
    query,
)
from .sample_planner import server
from .storage import Settings


class PlannerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.settings = Settings(Path(root.name), {})

    async def test_real_stdio(self):
        result = await query(self.settings, SamplingRequest())
        self.assertEqual(result["intervalSeconds"], 10)
        self.assertEqual(result["transport"], "demo")

    async def test_generic_planner_mcp_uses_discovered_schema_and_metadata(self):
        schema = await discover_planner(self.settings)
        self.assertEqual(schema["tool"], "plan_project")
        self.assertEqual(schema["inputSchema"]["required"], ["sceneMetadata", "objective"])
        result = await invoke_planner(
            self.settings,
            {
                "sceneMetadata": {"title": "学习工程", "platforms": [], "areas": []},
                "objective": "检查配置",
            },
        )
        self.assertEqual(result["tool"], "plan_project")
        self.assertEqual(result["result"]["title"], "学习工程")
        with self.assertRaisesRegex(ValueError, "schema"):
            await invoke_planner(self.settings, {"scene": {}, "goal": "invalid"})

    async def test_http_discovery_call_and_contract_errors(self):
        sock = socket.socket()
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        app = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), log_level="error"))
        task = asyncio.create_task(app.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(8):
                while not app.started:
                    if task.done():
                        await task
                    await asyncio.sleep(0.02)
            url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
            self.settings.env.update(AFSIM_MCP_MODE="http", AFSIM_MCP_URL=url)
            self.assertEqual((await query(self.settings))["tool"], "plan_sampling")
            self.assertEqual((await query(self.settings, SamplingRequest()))["intervalSeconds"], 10)
            with self.assertRaisesRegex(ValueError, "间隔"):
                await query(self.settings, SamplingRequest(durationSeconds=6, sampleCount=4))
            self.settings.env["AFSIM_MCP_SAMPLING_TOOL"] = "missing"
            self.assertFalse((await query(self.settings))["ok"])
            self.settings.env["AFSIM_MCP_TOOL"] = "plan_project"
            plan = await invoke_planner(
                self.settings,
                {
                    "sceneMetadata": {"title": "HTTP 学习", "platforms": [], "areas": []},
                    "objective": "检查工程",
                },
            )
            self.assertEqual(plan["transport"], "http")
        finally:
            app.should_exit = True
            await asyncio.wait_for(task, 5)

    async def test_reject_unsafe_inputs(self):
        with self.assertRaisesRegex(ValueError, "本地 JSON Schema 引用"):
            _check_local_schema({"$ref": "https://example.test/schema.json"})
        for url in [
            "file:///tmp/x",
            "http://example.org",
            "https://me:pass@example.org",
            "https://example.org/?token=value",
        ]:
            with self.assertRaises(ValueError):
                endpoint(url)
        with self.assertRaises(ValueError):
            SamplingRequest.model_validate({"sampleCount": 30, "durationSeconds": 10})
        with self.assertRaises(ValueError):
            SamplingRequest.model_validate({"url": "http://127.0.0.1"})
        self.settings.env["AFSIM_MCP_MODE"] = "off"
        with self.assertRaisesRegex(ValueError, "未启用"):
            await query(self.settings)
