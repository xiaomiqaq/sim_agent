"""Dedicated simulation analysis subagent that evaluates whether a strategy met its goals."""

import asyncio
from typing import Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, wrap_model_call
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field

from .module_registry import detect_active_module_ids, read_module_entry, render_catalog
from .scenario import Input
from .simulation import read_run_log
from .storage import dump

PROMPT = """You are analysis-agent, the AFSIM simulation results analyst.
Your sole responsibility is to determine whether the current round's strategy actually achieved
the mission goals based strictly on persisted simulation evidence (events.evt, stdout.log,
stderr.log, run manifest, and the round's saved plan & metadata).

Workflow:
1. Call read_run_context with the runId to inspect the mission goal, success criteria, round plan,
   scenario metadata, process status, and event summary.
2. Call read_run_logs (stdout / events / stderr) when needed to inspect WSF_SCRIPT_PROCESSOR
   observations, weapon engagements, detections, losses, or runtime errors.
3. Call save_analysis with a clear verdict ("met", "not_met", "partial", or "failed"), concise
   analysisSummary, concrete failureReason (if not fully met), actionable advice for the next
   strategy iteration, shouldIterate (true if another planning round is needed), keyMetrics
   (2 to 4 mission-specific headline KPIs), and per-objective assessments backed by observed evidence.

Rules:
- Never fabricate simulation events, hits, detections, or platform outcomes.
- Distinguish process/script failure (failed) from tactical/strategy failure (not_met / partial).
- In `objectives`, evaluate ONLY substantive mission/tactical goals from `missionGoal`,
  `successCriteria`, and the round's tactical intent (typically 1-3 focused goals). NEVER add
  boilerplate technical checks such as "no syntax/fatal errors", "exitCode == 0", "ran for N seconds",
  or "output files created" — a completed run already implies valid syntax.
- In `keyMetrics`, include 2-4 KPIs directly relevant to THIS mission (e.g., for coverage:
  累计区域覆盖率, 时间平均覆盖率, 首次覆盖时间, 有效网格点; for combat: 目标探测, 武器命中/发射, 己方战损).
  Do NOT emit irrelevant zero-valued combat metrics on non-combat tasks.
- If the strategy failed or only partially met goals, give concrete, tactical and parameter-level
  advice so planner-agent can improve the next round.
- Keep user-facing text concise and scannable:
  - `analysisSummary`: 1-2 short Chinese sentences (<= 80 characters) stating only the core result
    and key numbers vs. target. Do NOT dump log line numbers, formatting quirks, or debug steps.
  - `advice`: 1 short actionable sentence (<= 60 characters). If `verdict == "met"` and
    `shouldIterate == False`, write `"当前方案已达标，无需继续迭代。"` (or add at most 1 brief
    optional tip), never a multi-point essay.
  - `objectives[].detail`: 1 concise sentence comparing the measured value with the target threshold.
- Only a successful save_analysis receipt means analysis is complete.
"""


class ObjectiveAssessment(Input):
    goal: str = Field(min_length=1, max_length=300)
    status: Literal["met", "not_met", "unknown"]
    detail: str = Field(min_length=1, max_length=1000)
    evidence: str = Field(default="", max_length=500)


class KeyMetric(Input):
    label: str = Field(min_length=1, max_length=60)
    value: str = Field(min_length=1, max_length=60)
    target: str = Field(default="", max_length=80)
    status: Literal["met", "not_met", "info"] = "info"


class SaveAnalysisInput(Input):
    runId: str = Field(min_length=1, max_length=100)
    verdict: Literal["met", "not_met", "partial", "failed"]
    analysisSummary: str = Field(min_length=1, max_length=2000)
    failureReason: str = Field(default="", max_length=2000)
    advice: str = Field(default="", max_length=2000)
    shouldIterate: bool
    keyMetrics: list[KeyMetric] = Field(default_factory=list, max_length=6)
    objectives: list[ObjectiveAssessment] = Field(default_factory=list, max_length=30)


def save_run_analysis(project, request: SaveAnalysisInput):
    data = project.snapshot()
    run = next((r for r in data.get("runs", []) if r.get("runId") == request.runId), None)
    if not run:
        raise ValueError("未找到对应的运行记录，无法保存分析结论")
    item = next((r for r in data.get("iterations", []) if r.get("runId") == request.runId), None)
    if not item:
        raise ValueError("未找到对应的轮次记录")
    objectives = [obj.model_dump() for obj in request.objectives]
    key_metrics = [m.model_dump() for m in request.keyMetrics]
    item.update(
        verdict=request.verdict,
        analysisSummary=request.analysisSummary.strip(),
        failureReason=request.failureReason.strip() or item.get("failureReason") or None,
        advice=request.advice.strip(),
        shouldIterate=request.shouldIterate,
        objectives=objectives,
        keyMetrics=key_metrics,
    )
    data["stage"] = "analyze"
    project.save(data)
    return dict(
        ok=True,
        persisted=True,
        runId=request.runId,
        round=item["round"],
        strategy=item.get("strategy", ""),
        verdict=request.verdict,
        analysisSummary=item["analysisSummary"],
        failureReason=item.get("failureReason"),
        advice=item["advice"],
        shouldIterate=request.shouldIterate,
        allMet=request.verdict == "met",
        keyMetrics=key_metrics,
        objectives=objectives,
    )


def analysis_agent(model, project):
    gate = asyncio.Lock()

    async def run(state, config: RunnableConfig):
        async with gate:
            saved_receipt = None

            @tool
            async def read_run_context(runId: str = "") -> str:
                """Read the run manifest, event summary, round strategy/plan, and mission goal."""
                data = project.snapshot()
                runs = data.get("runs", [])
                if not runs:
                    return dump({"ok": False, "error": "当前工程还没有仿真运行记录"})
                target_id = runId.strip() or runs[0]["runId"]
                record = next((r for r in runs if r.get("runId") == target_id), None)
                if not record:
                    return dump({"ok": False, "error": f"未找到运行记录 {target_id}"})
                iteration = next(
                    (it for it in data.get("iterations", []) if it.get("runId") == target_id), None
                )
                scene = data.get("scene")
                scene_ref = (iteration or {}).get("sceneRef")
                if scene_ref and scene_ref != data.get("sceneRef"):
                    try:
                        scene = project.scene_view(scene_ref)
                    except ValueError:
                        pass
                return dump(
                    {
                        "ok": True,
                        "runId": target_id,
                        "missionGoal": data.get("missionGoal") or (scene or {}).get("missionGoal", ""),
                        "successCriteria": data.get("successCriteria")
                        or (scene or {}).get("successCriteria", []),
                        "analysisRequirements": (scene or {}).get("analysisRequirements", []),
                        "round": (iteration or {}).get("round"),
                        "strategy": (iteration or {}).get("strategy", ""),
                        "plan": (iteration or {}).get("plan"),
                        "sceneRef": scene_ref or data.get("sceneRef"),
                        "scene": scene,
                        "run": record,
                    }
                )

            @tool
            async def read_run_logs(
                runId: str,
                stream: Literal["stdout", "stderr", "events"] = "stdout",
                query: str = "",
                offset: int = 0,
                limit: int = 120,
            ) -> str:
                """Read or filter stdout.log, stderr.log, or events.evt for a simulation run."""
                try:
                    return dump(read_run_log(project, runId, stream, query, offset, limit))
                except (ValueError, OSError) as exc:
                    return dump({"ok": False, "error": str(exc)})

            @tool
            async def read_module(
                moduleId: str = "",
                section: Literal["all", "overview", "config", "output", "troubleshooting", "example"] = "all",
                query: str = "",
            ) -> str:
                """List custom AFSIM modules or read one module's output definition and limitations."""
                try:
                    return dump(read_module_entry(moduleId, section, query, settings=project.settings))
                except (ValueError, OSError) as exc:
                    return dump({"ok": False, "error": str(exc)})

            @tool(args_schema=SaveAnalysisInput)
            async def save_analysis(**kwargs) -> str:
                """Persist the structured round analysis verdict, failure reason, and iteration advice."""
                nonlocal saved_receipt
                try:
                    saved_receipt = save_run_analysis(project, SaveAnalysisInput(**kwargs))
                    return dump(saved_receipt)
                except (ValueError, OSError) as exc:
                    return dump({"ok": False, "error": str(exc)})

            @wrap_model_call
            async def finish_after_save(request, handler):
                if saved_receipt:
                    return AIMessage(content="Analyzed")
                return await handler(request)

            snap = project.snapshot()
            latest_run = (snap.get("runs") or [None])[0]
            active_ids = detect_active_module_ids(
                latest_run, snap.get("scene"), settings=project.settings
            )
            analyst_prompt = PROMPT + render_catalog(
                "analyst", project.settings, active_modules=active_ids
            )
            agent = create_agent(
                model=model,
                system_prompt=analyst_prompt,
                tools=[read_run_context, read_run_logs, read_module, save_analysis],
                middleware=[finish_after_save, ModelCallLimitMiddleware(run_limit=10)],
                checkpointer=InMemorySaver(),
            )
            await agent.ainvoke({"messages": state["messages"][-1:]}, config)
            receipt = saved_receipt or {"ok": False, "persisted": False, "error": "未保存分析结论"}
            return {"messages": [AIMessage(content=dump(receipt))], "structured_response": receipt}

    return {
        "name": "analysis-agent",
        "description": "Analyze completed or failed AFSIM simulation runs against mission goals, determine if the strategy succeeded, and produce failure causes and next-round iteration advice.",
        "runnable": RunnableLambda(run),
    }
