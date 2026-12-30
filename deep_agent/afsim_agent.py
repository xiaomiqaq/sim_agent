"""A delegated AFSIM engineer subagent with private drafts, isolated reference search, and simulation execution."""

import asyncio
import inspect
import tempfile
from typing import Literal
from uuid import uuid4

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, wrap_model_call
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field

from .authoring import Draft
from .coverage import CoverageRequest
from .scenario import Input
from .simulation import Run, read_run_log, simulate
from .storage import dump
from .study_agent import reference_agent

from .scenario import Input
from .simulation import Run, read_run_log, simulate
from .skills_loader import list_skill_files as _list_skill_files
from .skills_loader import read_skill_file as _read_skill_file
from .storage import dump
from .study_agent import reference_agent

PROMPT = """You are afsim-agent, a senior AFSIM 2.9.0 simulation engineer.
Your job is to translate authoritative scene metadata and mission plans into clean, modular,
runnable multi-file WSF projects, pass scenario_check.exe, and execute mission.exe automatically
(unless explicitly instructed source-only / check-only).

## Golden Rule (Skill-first, progressive disclosure)
Never invent WSF syntax from memory. Always start from verified templates and references in
`afsim-generate` Skill (fast, local, zero extra context bloat):
1. Call `read_metadata` first to inspect all authoritative platforms, coordinates, speeds (m/s!),
   routes, sensors, weapons, behaviors, engagements, and areas.
2. Before writing WSF files, consult verified Skill templates using `read_skill`:
   - Quick start & traps: `read_skill("refs/quick-ref.md")`
   - Available templates: `list_skill_files("templates")`
   - Zones: `read_skill("templates/zone/zones.txt")`
   - Track link + dynamic script processor: `read_skill("templates/processor/script_processor.txt")`
   - Explicit missile weapon: `read_skill("templates/weapon/explicit_missile.txt")`
   - Radar / geometric sensor: `read_skill("templates/sensor/radar_sensor.txt")` or `geometric_sensor.txt`
3. For specialized APIs or official demos not covered by Skill templates, call `lookup_reference`
   with concise English keywords (e.g. `WSF_RADAR_SENSOR`, `GoToLocation`, `WsfWeapon`).
4. When `scenario_check.exe` reports an error, FIRST call `read_skill("refs/errors-ref.md", query="<keyword>")`
   (and `memory/cold/lesson-index.md` / `lesson-root-causes.md` if an `[Exxx]` matches) to fix the
   root cause accurately with `edit_file`. Do NOT replace `processor ... WSF_SCRIPT_PROCESSOR` with `script`.

## Engineering & Alignment Standards
- Modular layout from project root (`scenario.txt` using static `include_once`, NO trailing semicolons `;`):
  - `zones/zones.txt` (global `zone <ascii_name> ... end_zone` for EVERY area in metadata, `# <原区域名>` comment)
  - `weapons/` (when weapons are required: `weapon_effects` -> missile `platform_type` -> `weapon`)
  - `sensors/` (when separate sensor types are helpful)
  - `platforms/` (`platform_type` with `internal_link data_mgr` -> `WSF_TRACK_PROCESSOR` and `WSF_SCRIPT_PROCESSOR`)
  - `scenario/` (platform instances, exact coordinates, speeds with explicit `m/s` or converted `kts`, full routes)
  - `config/` (`random_seed`, `event_output` to `events.evt` with `enable all`, single `end_time` 1..86400 sec)
- Safety: UTF-8 text only (.txt/.wsf/.inc/.md). Never use `file_path`, `FileIO`, `System`, absolute host paths, or `..`.
- Revisions: call `load_version(scenarioId)` first, then `read_file` and `edit_file` while preserving modular structure.
- For C100217 sensor area coverage, call configure_sensor_coverage on the completed draft before
  finish_project. Use the exact platform and sensor instance names. Preserve an existing block
  on revisions or edit it in place. Only report measured results from summary.coverage.
- Call `finish_project` after writing (`finish_project` checks include tree, metadata alignment, and `scenario_check.exe`).
- Once `finish_project` succeeds, call `run_simulation(scenarioId, strategy)` automatically. On runtime failure,
  call `read_simulation_log`, fix in a fresh version via `load_version`, and re-run (max 2 runs per task).
- Only verified tool receipts prove saved versions or completed runs. Never fabricate outcomes."""


class PublishInput(Input):
    summary: str = Field(default="", max_length=1000)


class SimulateInput(Input):
    scenarioId: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    strategy: str = Field(default="", max_length=500)


def draft_tools(draft_or_box, librarian, allow_run=True):
    state_box = (
        draft_or_box
        if isinstance(draft_or_box, dict)
        else {"draft": draft_or_box, "new_draft": None, "receipt": None, "last_run": None, "runs": 0}
    )
    gate = asyncio.Lock()

    async def safe(operation, *args):
        try:
            async with gate:
                result = operation(*args)
                return dump(await result if inspect.isawaitable(result) else result)
        except (OSError, ValueError, KeyError) as exc:
            return dump(
                {
                    "ok": False,
                    "error": str(exc) if isinstance(exc, ValueError) else "无法访问该版本或草稿文件",
                }
            )

    @tool
    async def read_metadata() -> str:
        """Read the authoritative scene metadata and current plan for this project."""
        snapshot = state_box["draft"].project.snapshot()
        if not snapshot.get("sceneRef") or not snapshot.get("scene"):
            return dump({"ok": False, "error": "请先创建场景元数据"})
        return dump(
            {
                "ok": True,
                "sceneRef": snapshot["sceneRef"],
                "missionGoal": snapshot.get("missionGoal")
                or snapshot["scene"].get("missionGoal", ""),
                "successCriteria": snapshot.get("successCriteria")
                or snapshot["scene"].get("successCriteria", []),
                "scene": snapshot["scene"],
                "planPath": snapshot.get("planPath"),
                "plan": snapshot.get("plan"),
            }
        )

    @tool
    async def write_file(path: str, content: str) -> str:
        """Create or replace one source file inside this task's draft."""
        return await safe(state_box["draft"].write, path, content)

    @tool
    async def edit_file(path: str, old: str, new: str) -> str:
        """Replace one unique literal string in an existing draft file."""
        return await safe(state_box["draft"].edit, path, old, new)

    @tool
    async def remove_file(path: str) -> str:
        """Remove one file from this draft only. Published files are immutable."""
        return await safe(state_box["draft"].remove, path)

    @tool
    async def read_file(path: str) -> str:
        """Read a previously written draft file, never a host path."""
        return await safe(state_box["draft"].read, path)

    @tool
    async def list_files() -> str:
        """List the current draft files."""
        return dump(sorted(state_box["draft"].files))

    @tool
    async def load_version(scenarioId: str) -> str:
        """Copy a published WSF version from the same project into an empty editable draft."""
        async def _clone():
            if state_box["draft"].receipt is not None and state_box.get("new_draft"):
                state_box["draft"] = state_box["new_draft"]()
            return state_box["draft"].clone(scenarioId)

        return await safe(_clone)

    @tool(args_schema=CoverageRequest)
    async def configure_sensor_coverage(**kwargs) -> str:
        """Append one C100217 radar or EO/IR area coverage request to a draft before publishing."""
        return await safe(CoverageRequest(**kwargs).attach, state_box["draft"])

    @tool(args_schema=PublishInput)
    async def finish_project(summary: str = "") -> str:
        """Validate with scenario_check.exe and save this WSF source version, keeping authoritative metadata intact."""
        async def _publish():
            result = await state_box["draft"].publish(summary)
            if result.get("ok"):
                state_box["receipt"] = result
            return result

        return await safe(_publish)

    @tool
    async def list_skill_files(subdir: str = "") -> str:
        """List docs, error indices, lessons and verified WSF templates inside afsim-generate Skill."""
        return await safe(_list_skill_files, subdir)

    @tool
    async def read_skill(path: str = "SKILL.md", query: str = "", startLine: int = 1, maxLines: int = 140) -> str:
        """Read a Skill file or search inside it (e.g. refs/quick-ref.md, refs/errors-ref.md, templates/...)."""
        return await safe(_read_skill_file, path, query, startLine, maxLines)

    @tool
    async def lookup_reference(question: str) -> str:
        """Ask an isolated read-only AFSIM search agent (afsim_doc & afsim_demos) a syntax or demo question."""
        try:
            result = await librarian.ainvoke(
                {"messages": [{"role": "user", "content": question}]},
                config={"configurable": {"thread_id": uuid4().hex}, "recursion_limit": 60},
            )
            return result["messages"][-1].text
        except Exception as exc:  # noqa: BLE001
            return dump(
                {
                    "ok": False,
                    "error": f"参考检索未完成（{type(exc).__name__}），请先使用 read_skill 查阅模板与速查，或缩小关键词重试。",
                }
            )

    @tool(args_schema=SimulateInput)
    async def run_simulation(scenarioId: str, strategy: str = "") -> str:
        """Execute a published WSF version using AFSIM mission.exe and return the recorded run result."""
        async def _run():
            if state_box["runs"] >= 2:
                raise ValueError("本次工程编写任务已达到最大仿真尝试次数（2 次），请先汇报结果")
            state_box["runs"] += 1
            record = await simulate(
                state_box["draft"].project,
                Run(scenarioId=scenarioId, strategy=strategy),
                lambda _label: None,
            )
            state_box["last_run"] = record
            return record

        return await safe(_run)

    @tool
    async def read_simulation_log(
        runId: str,
        stream: Literal["stdout", "stderr", "events"] = "stderr",
        query: str = "",
        offset: int = 0,
        limit: int = 100,
    ) -> str:
        """Read stdout, stderr or events.evt from a simulation run to diagnose WSF runtime errors."""
        return await safe(read_run_log, state_box["draft"].project, runId, stream, query, offset, limit)

    tools = [
        read_metadata,
        list_skill_files,
        read_skill,
        write_file,
        edit_file,
        remove_file,
        read_file,
        list_files,
        load_version,
        configure_sensor_coverage,
        finish_project,
    ]
    if allow_run:
        tools.extend([run_simulation, read_simulation_log])
    if librarian is not None:
        tools.append(lookup_reference)
    return tools


def author_agent(model, project, references):
    lock = asyncio.Lock()

    async def author(state, config: RunnableConfig):
        # No draft or message history is shared between separate delegations.
        async with lock:
            snapshot = project.snapshot()
            if (
                not snapshot.get("sceneRef")
                or not snapshot.get("planPath")
                or snapshot.get("planSceneRef") != snapshot.get("sceneRef")
            ):
                receipt = {
                    "ok": False,
                    "persisted": False,
                    "error": "请先完成场景元数据和规划，再编写 AFSIM 工程",
                }
                return {"messages": [AIMessage(content=dump(receipt))], "structured_response": receipt}
            root = project.file("drafts")
            root.mkdir(parents=True, exist_ok=True)
            require_approval = project.settings.get("AFSIM_REQUIRE_RUN_APPROVAL", "0") == "1"
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                counter = {"n": 0}

                def make_draft():
                    counter["n"] += 1
                    sub = tempfile.mkdtemp(dir=tmp, prefix=f"rev-{counter['n']}-")
                    return Draft(project, sub)

                state_box = {
                    "draft": make_draft(),
                    "new_draft": make_draft,
                    "receipt": None,
                    "last_run": None,
                    "runs": 0,
                }

                @wrap_model_call
                async def finish_when_done(request, handler):
                    if state_box["last_run"] and state_box["last_run"].get("status") == "succeeded":
                        return AIMessage(content="Saved and simulated")
                    if require_approval and state_box["receipt"]:
                        return AIMessage(content="Saved")
                    return await handler(request)

                librarian = reference_agent(model, references)["runnable"] if references else None
                agent = create_agent(
                    model=model,
                    system_prompt=PROMPT,
                    tools=draft_tools(state_box, librarian, allow_run=not require_approval),
                    middleware=[finish_when_done, ModelCallLimitMiddleware(run_limit=30)],
                    checkpointer=InMemorySaver(),
                )
                sub_config = {
                    **config,
                    "recursion_limit": max(int(config.get("recursion_limit") or 0), 90),
                }
                result = await agent.ainvoke({"messages": state["messages"][-1:]}, sub_config)
                if state_box["receipt"]:
                    receipt = {**state_box["receipt"]}
                    if state_box["last_run"]:
                        receipt["run"] = state_box["last_run"]
                else:
                    receipt = {
                        "ok": False,
                        "persisted": False,
                        "error": "未保存任何场景版本",
                        "note": result["messages"][-1].text[:500],
                    }
                return {"messages": [AIMessage(content=dump(receipt))], "structured_response": receipt}

    return {
        "name": "afsim-agent",
        "description": "Author modular multi-file WSF projects (preferring WSF_SCRIPT_PROCESSOR), verify via scenario_check.exe, and run via mission.exe. Uses isolated reference search for afsim_doc and afsim_demos.",
        "runnable": RunnableLambda(author),
    }
