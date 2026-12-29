import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from .api import create_app
from .mcp_config import config_path, effective
from .storage import Settings


class ConfigTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.settings = Settings(
            Path(root.name),
            {
                "AFSIM_MCP_MODE": "http",
                "AFSIM_MCP_TOKEN": "original-secret",
                "AFSIM_MCP_URL": "https://example.test/mcp",
            },
        )
        self.client = self.enterContext(
            TestClient(
                create_app(self.settings),
                client=("127.0.0.1", 4242),
                headers={"x-afsim-settings": "workbench"},
            )
        )
        self.url = "/settings/mcp"
        self.http = {"mode": "http", "url": "https://example.test/mcp", "tool": "sample"}

    def test_override_reloads_and_reset(self):
        response = self.client.get(self.url)
        self.assertTrue(response.json()["hasToken"])
        self.assertNotIn("original-secret", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.put(self.url, json=self.http).status_code, 200)
        fresh = Settings(self.settings.root, dict(self.settings.env))
        self.assertEqual(effective(fresh).get("AFSIM_MCP_TOOL"), "sample")
        self.assertEqual(effective(fresh).get("AFSIM_MCP_TOKEN"), "original-secret")
        self.assertNotIn("original-secret", config_path(self.settings).read_text())
        self.client.put(self.url, json={"mode": "off"})
        self.assertEqual(effective(fresh).get("AFSIM_MCP_MODE"), "off")
        self.assertEqual(self.client.delete(self.url).json()["source"], "env")
        self.assertFalse(config_path(fresh).exists())

    def test_no_secret_transfer_or_echo(self):
        for url in (
            "http://external.test",
            "https://me:secret@external.test",
            "https://example.test/?token=bad",
            "http://localhost:99999",
        ):
            response = self.client.put(self.url, json={**self.http, "url": url, "token": "private-key"})
            self.assertEqual(response.status_code, 400)
            self.assertNotIn("private-key", response.text)
        response = self.client.put(self.url, json={**self.http, "url": "https://another.test/mcp"})
        self.assertFalse(response.json()["hasToken"])
        self.assertFalse(effective(self.settings).get("AFSIM_MCP_TOKEN"))

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_token_encrypted_and_removable(self):
        response = self.client.put(self.url, json={**self.http, "token": "test-token-42"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("test-token-42", response.text + config_path(self.settings).read_text())
        self.assertEqual(effective(self.settings).get("AFSIM_MCP_TOKEN"), "test-token-42")
        self.client.put(self.url, json={**self.http, "clearToken": True})
        self.assertFalse(effective(self.settings).get("AFSIM_MCP_TOKEN"))

    def test_test_only_probes_and_never_saves(self):
        response = self.client.post(self.url, json={"mode": "demo"})
        self.assertEqual(response.json()["tool"], "plan_project")
        self.assertIn("inputSchema", response.json())
        self.assertFalse(config_path(self.settings).exists())
        self.assertEqual(self.client.get(self.url).json()["mode"], "http")
        with patch("deep_agent.planner_mcp.ClientSession.call_tool", new_callable=AsyncMock) as call:
            self.assertEqual(self.client.post(self.url, json={"mode": "off"}).status_code, 400)
            call.assert_not_called()

    def test_protects_local_settings(self):
        for headers in ({"origin": "https://foreign.test"}, {"x-afsim-settings": "bad"}):
            self.assertEqual(self.client.get(self.url, headers=headers).status_code, 403)
        self.settings.env["B4_INTERNAL_TOKEN"] = "lock"
        self.assertEqual(self.client.put(self.url, json=self.http).status_code, 403)
