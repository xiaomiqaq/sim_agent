import json
import tempfile
import unittest
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda

from .eval_afsim_agent import (
    EvalTracer,
    build_cases,
    parse_args,
    render_markdown_report,
    run_suite,
    select_cases,
)
from .study_agent import reference_agent


class EvalAfsimAgentTests(unittest.IsolatedAsyncioTestCase):
    def test_case_catalog_and_selection(self):
        cases = build_cases()
        self.assertEqual([c.code for c in cases], ["L1", "L2", "L3", "L4", "L5"])
        subset = select_cases("l1, L4")
        self.assertEqual([c.code for c in subset], ["L1", "L4"])
        with self.assertRaises(ValueError):
            select_cases("L99")

    async def test_dry_run_and_report_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "eval-out"
            args = parse_args(
                ["--cases", "L1,L3,L5", "--dry-run", "--model", "Qwen2.5-27B", "--out-dir", str(out_dir)]
            )
            result_dir = await run_suite(args)
            self.assertEqual(result_dir, out_dir.resolve())
            report = json.loads((out_dir / "report.json").read_text("utf8"))
            self.assertEqual(report["meta"]["model"], "Qwen2.5-27B")
            self.assertEqual([r["code"] for r in report["results"]], ["L1", "L3", "L5"])
            # L5 standalone dry-run seeds a baseline wsf-* scenario version automatically
            self.assertTrue(str(report["results"][2]["scenarioId"]).startswith("wsf-"))
            md = (out_dir / "report.md").read_text("utf8")
            self.assertIn("# afsim-agent 隔离能力评估报告", md)
            self.assertIn("Qwen2.5-27B", md)
            self.assertIn("L5 基于已有版本的增量修订", md)

    async def test_tracer_counts_retries_writes_trace_and_draft_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "trace.jsonl"
            snap = Path(tmp) / "draft_snapshot"
            tracer = EvalTracer(trace, draft_snapshot_dir=snap)
            await tracer.on_tool_start({"name": "lookup_reference"}, '{"question":"WSF_SCRIPT_PROCESSOR"}', run_id="1")
            await tracer.on_tool_end("docs/wsf.rst:10", run_id="1")
            await tracer.on_tool_start(
                {"name": "write_file"},
                json.dumps({"path": "config/run.txt", "content": "end_time 60 sec\n"}),
                run_id="w1",
            )
            await tracer.on_tool_end('{"ok":true}', run_id="w1")
            await tracer.on_tool_start(
                {"name": "edit_file"},
                json.dumps({"path": "config/run.txt", "old": "60 sec", "new": "120 sec"}),
                run_id="e1",
            )
            await tracer.on_tool_end('{"ok":true}', run_id="e1")
            await tracer.on_tool_start({"name": "finish_project"}, "{}", run_id="2")
            await tracer.on_tool_end('{"ok":false,"error":"语法校验失败，请修复草稿"}', run_id="2")
            self.assertEqual(tracer.calls["lookup_reference"], 1)
            self.assertEqual(tracer.calls["finish_project"], 1)
            self.assertEqual(tracer.check_failures, 1)
            self.assertEqual((snap / "config" / "run.txt").read_text("utf8"), "end_time 120 sec\n")
            lines = trace.read_text("utf8").splitlines()
            self.assertEqual(len(lines), 8)
            md = render_markdown_report(
                {
                    "timestamp": "2026-12-30T09:00:00",
                    "model": "test",
                    "baseUrl": "http://127.0.0.1:8000/v1",
                    "temperature": 0.0,
                    "timeout": 180,
                    "useReference": True,
                },
                [],
            )
            self.assertIn("0 / 0 PASS", md)

    async def test_reference_agent_forces_summary_before_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            docs = root / "afsim_doc/html/_sources/docs"
            docs.mkdir(parents=True)
            (docs / "wsf_script_processor.rst.txt").write_text(
                "WSF_SCRIPT_PROCESSOR\nupdate_interval\n", encoding="utf8"
            )

            bound_calls = []

            class SpyModel:
                def __init__(self):
                    self.step = 0

                def _make(self, count, tool_choice=None):
                    def call(messages):
                        bound_calls.append(tool_choice or count)
                        idx = self.step
                        self.step += 1
                        if count == 0 or tool_choice == "none":
                            return AIMessage(content="总结：wsf_script_processor.rst.txt:2 update_interval")
                        return AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "id": f"t{idx}",
                                    "name": "searchReference",
                                    "args": {"query": "update_interval", "source": "docs"},
                                }
                            ],
                        )

                    return RunnableLambda(call)

                def bind(self, **kwargs):
                    return self._make(0, kwargs.get("tool_choice"))

                def bind_tools(self, tools, **kwargs):
                    return self._make(len(tools), kwargs.get("tool_choice"))

            spy_agent = reference_agent(SpyModel(), root)["runnable"]
            result = await spy_agent.ainvoke(
                {"messages": [HumanMessage(content="查 update_interval")]},
                config={"configurable": {"thread_id": "t-summary"}, "recursion_limit": 30},
            )
            final_text = result["messages"][-1].text
            self.assertIn("总结", final_text)
            self.assertNotIn("Model call limits exceeded", final_text)
            self.assertIn("none", bound_calls)

    async def test_reference_agent_strips_stubborn_tool_calls_after_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            docs = root / "afsim_doc/html/_sources/docs"
            docs.mkdir(parents=True)
            (docs / "wsf_explicit_weapon.rst.txt").write_text(
                "WSF_EXPLICIT_WEAPON\nlaunched_platform_type\n", encoding="utf8"
            )

            class StubbornModel:
                def __init__(self):
                    self.step = 0

                def _call(self, messages):
                    idx = self.step
                    self.step += 1
                    # Always return tool_calls even when tool_choice='none' is set!
                    return AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": f"s{idx}",
                                "name": "searchReference",
                                "args": {"query": "WSF_EXPLICIT_WEAPON", "source": "docs"},
                            }
                        ],
                    )

                def bind(self, **kwargs):
                    return RunnableLambda(self._call)

                def bind_tools(self, tools, **kwargs):
                    return RunnableLambda(self._call)

            stubborn = reference_agent(StubbornModel(), root)["runnable"]
            result = await stubborn.ainvoke(
                {"messages": [HumanMessage(content="查 WSF_EXPLICIT_WEAPON")]},
                config={"configurable": {"thread_id": "t-stubborn"}, "recursion_limit": 30},
            )
            final_msg = result["messages"][-1]
            self.assertEqual(final_msg.tool_calls, [])
            self.assertIn("WSF_EXPLICIT_WEAPON", final_msg.text)
            self.assertNotIn("Model call limits exceeded", final_msg.text)

    async def test_lookup_reference_isolates_subagent_exception(self):
        import json as _json
        from .afsim_agent import draft_tools
        from .authoring import Draft
        from .storage import Project, Settings

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = Project(Settings(root, {}), "eval", "iso")
            draft = Draft(project, root)

            class ExplodingLibrarian:
                async def ainvoke(self, *args, **kwargs):
                    raise RuntimeError("boom")

            tools = {t.name: t for t in draft_tools(draft, ExplodingLibrarian())}
            resp = _json.loads(await tools["lookup_reference"].ainvoke({"question": "WSF_RADAR_SENSOR"}))
            self.assertFalse(resp["ok"])
            self.assertIn("read_skill", resp["error"])
