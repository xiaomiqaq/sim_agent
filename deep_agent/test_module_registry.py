import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .authoring import Draft
from .module_registry import (
    check_available,
    conflict_warnings_for_query,
    detect_active_module_ids,
    find_module,
    load_modules,
    read_module_entry,
    render_catalog,
    troubleshooting_for_error,
    verify_modules,
)
from .references import list_entries, read_excerpt, search
from .scenario import Preview, normalize_scene
from .storage import Project, Settings


class ModuleRegistryTests(unittest.IsolatedAsyncioTestCase):
    def test_builtin_sensor_coverage_pack_and_verify(self):
        cfg = Settings.load()
        mod = find_module("c100217.sensor_coverage", settings=cfg)
        self.assertIsNotNone(mod)
        detail = read_module_entry("c100217.sensor_coverage", section="all", settings=cfg)
        self.assertTrue(detail["ok"])
        self.assertIn("Configuration", detail["content"])
        self.assertIn("Output", detail["content"])
        self.assertIn("inputSchema", detail)
        self.assertIn("zone", detail["inputSchema"]["properties"])
        self.assertIn("examples/basic.txt", detail["examples"])
        self.assertTrue(detail["module"]["availability"]["available"])

        report = verify_modules(settings=cfg)
        self.assertTrue(report["ok"], report)
        self.assertGreaterEqual(report["count"], 1)

    def test_external_module_hot_reload_and_plugin_availability(self):
        with tempfile.TemporaryDirectory() as tmp:
            ext_root = Path(tmp) / "ext_modules"
            mod_dir = ext_root / "demo_stat"
            mod_dir.mkdir(parents=True)
            manifest = {
                "id": "custom.demo_stat",
                "name": "示例统计模块",
                "version": "0.1.0",
                "level": 1,
                "description": "统计自定义事件次数",
                "analysisTypes": ["event_stat"],
                "keywords": ["事件统计"],
                "capabilities": ["event_count"],
                "runtime": {"plugin": "DEMO_STAT.dll"},
                "authoring": {"keyword": "demo_stat"},
            }
            (mod_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf8")
            (mod_dir / "guide.md").write_text(
                "## Configuration\n配置 demo_stat 块。\n\n## Output\n输出 event_count。\n",
                encoding="utf8",
            )
            settings = Settings(Path(tmp), {"AFSIM_MODULES_DIRS": str(ext_root)})
            listed = read_module_entry(query="事件统计", settings=settings)
            self.assertTrue(listed["ok"])
            self.assertEqual(listed["count"], 1)
            self.assertEqual(listed["modules"][0]["id"], "custom.demo_stat")
            self.assertFalse(listed["modules"][0]["availability"]["available"])

            # Place fake plugin into WSF_PLUGIN_PATH and verify availability switches to True
            plugin_dir = Path(tmp) / "plugins"
            plugin_dir.mkdir()
            (plugin_dir / "DEMO_STAT.dll").write_bytes(b"mz")
            settings_with_plugin = Settings(
                Path(tmp),
                {"AFSIM_MODULES_DIRS": str(ext_root), "WSF_PLUGIN_PATH": str(plugin_dir)},
            )
            self.assertTrue(check_available(find_module("custom.demo_stat", settings=settings_with_plugin).manifest, settings_with_plugin)["available"])

            # Edit guide.md and ensure mtime cache refreshes without restart
            import time
            time.sleep(0.02)
            (mod_dir / "guide.md").write_text(
                "## Configuration\n已热更新的配置说明 v2。\n\n## Output\n输出 event_count_v2。\n",
                encoding="utf8",
            )
            updated = read_module_entry("custom.demo_stat", section="config", settings=settings)
            self.assertIn("已热更新的配置说明 v2", updated["content"])

    def test_role_scoped_catalog_projections(self):
        mgr = render_catalog("manager")
        self.assertIn("c100217.sensor_coverage", mgr)
        self.assertIn("analysisRequirements", mgr)
        author = render_catalog("author")
        self.assertIn("configure_sensor_coverage", author)
        self.assertIn("WSF_SENSOR_COVERAGE", author)
        # Analyst gets empty string when no custom module is active
        self.assertEqual(render_catalog("analyst", active_modules=[]), "")
        active = detect_active_module_ids(
            run_record={"summary": {"summary": {"coverage": {"cumulative_coverage": 0.5}}}},
            scene={},
        )
        self.assertEqual(active, ["c100217.sensor_coverage"])
        analyst = render_catalog("analyst", active_modules=active)
        self.assertIn("cumulative_coverage", analyst)
        self.assertIn("summary.coverage", analyst)

    def test_conflict_warning_and_modules_reference_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            docs = base / "afsim_doc/html/_sources/docs"
            docs.mkdir(parents=True)
            (docs / "wsf_sensor_coverage.rst.txt").write_text("WSF_SENSOR_COVERAGE syntax\n", encoding="utf8")
            mods = base / "afsim_modules/sensor_coverage"
            mods.mkdir(parents=True)
            (mods / "manifest.json").write_text(
                json.dumps(
                    {
                        "id": "c100217.sensor_coverage",
                        "name": "传感器区域覆盖率分析",
                        "description": "自研覆盖率",
                        "disambiguation": {"officialSimilar": ["WSF_SENSOR_COVERAGE", "coverage"]},
                        "errorPatterns": ["sensor_coverage", "C100217"],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf8",
            )
            (mods / "guide.md").write_text("## Troubleshooting\n检查 C100217.dll 插件目录。\n", encoding="utf8")

            res = search(base, "docs", "WSF_SENSOR_COVERAGE")
            self.assertTrue(res["hits"])
            self.assertIn("customModuleWarnings", res)
            self.assertEqual(res["customModuleWarnings"][0]["moduleId"], "c100217.sensor_coverage")

            mod_hits = search(base, "modules", "C100217")
            self.assertTrue(mod_hits["available"])
            self.assertTrue(mod_hits["hits"])

            entries = list_entries(base, "modules")
            self.assertTrue(entries["available"])
            excerpt = read_excerpt(base, "modules", mod_hits["hits"][0]["path"])
            self.assertTrue(excerpt["available"])

            # Add a new module file dynamically and confirm mtime cache invalidation
            import time
            time.sleep(0.02)
            extra_mod = base / "afsim_modules/new_mod"
            extra_mod.mkdir()
            (extra_mod / "notes.md").write_text("UNIQUE_DYNAMIC_TOKEN_99\n", encoding="utf8")
            dyn_hits = search(base, "modules", "UNIQUE_DYNAMIC_TOKEN_99")
            self.assertTrue(dyn_hits["hits"])

            hints = troubleshooting_for_error("Unknown command: sensor_coverage", base=base)
            self.assertEqual(len(hints), 1)
            self.assertIn("C100217.dll", hints[0]["troubleshooting"])

            warnings = conflict_warnings_for_query("WSF_SENSOR_COVERAGE", base=base)
            self.assertEqual(warnings[0]["moduleId"], "c100217.sensor_coverage")

    async def test_metadata_analysis_requirements_enforced_at_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = Project(Settings(root, {}), "local", "req-check")
            scene, _ = normalize_scene(
                Preview(
                    title="覆盖率需求门禁",
                    deployment=[],
                    areas=[],
                    analysisRequirements=[
                        {
                            "type": "area_coverage",
                            "metrics": ["cumulative_coverage"],
                            "provider": "c100217.sensor_coverage",
                            "required": True,
                        }
                    ],
                )
            )
            self.assertEqual(scene["analysisRequirements"][0]["provider"], "c100217.sensor_coverage")
            project.save(
                {
                    **project.snapshot(),
                    "sceneRef": "meta-req",
                    "scene": scene,
                    "planSceneRef": "meta-req",
                    "planPath": "plans/p-req",
                    "plan": {"title": "规划", "tasks": []},
                    "stage": "plan",
                },
                pin_scene=True,
            )
            draft = Draft(project, root / "draft")
            draft.write("scenario.txt", "end_time 60 sec\n")
            missing = await draft.publish()
            self.assertFalse(missing["ok"])
            self.assertIn("c100217.sensor_coverage", missing["error"])

            draft.write(
                "scenario.txt",
                "\n".join(
                    [
                        "end_time 60 sec",
                        "sensor_coverage",
                        "   platform p1",
                        "   sensor s1",
                        "   center_latitude 0.0",
                        "   center_longitude 0.0",
                        "   length 10 km",
                        "   width 10 km",
                        "   sample_height 100 m",
                        "end_sensor_coverage",
                    ]
                ),
            )
            ok = await draft.publish()
            self.assertTrue(ok["ok"], ok)
            self.assertEqual(ok["check"]["status"], "ready")
            self.assertEqual(ok["check"]["mode"], "mission_direct")

    def test_builtin_load_modules_returns_list(self):
        mods = load_modules()
        self.assertTrue(any(m.manifest.id == "c100217.sensor_coverage" for m in mods))
