"""Isolated Method-B evaluation harness for benchmarking afsim-agent on small/local LLMs.

Skips the main manager agent and planner-agent by pre-seeding authoritative Meta-data
and Plan versions inside a clean output folder under test_output/afsim_eval/, then
invokes author_agent() directly against the configured OpenAI-compatible model and
local AFSIM executables (scenario_check.exe / mission.exe).

Usage examples:
  uv run --project deep_agent --locked python -m deep_agent.eval_afsim_agent --list
  uv run --project deep_agent --locked python -m deep_agent.eval_afsim_agent --cases L1,L2 --model Qwen2.5-27B --base-url http://127.0.0.1:8000/v1
  uv run --project deep_agent --locked python -m deep_agent.eval_afsim_agent --cases all --no-reference
"""

import argparse
import ast
import asyncio
import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from .afsim_agent import author_agent
from .authoring import Draft
from .scenario import ScenePatch
from .simulation import read_run_log
from .storage import HERE, Project, Settings, write_json
from .tools import MetadataRequest, Plan, create_metadata, save_plan, update_metadata


@dataclass(frozen=True)
class EvalCase:
    code: str
    name: str
    level: str
    description: str
    metadata: MetadataRequest
    plan: Plan
    instruction: str
    expect_stdout: str = ""
    min_stdout_hits: int = 0
    min_detections: int = 0
    min_weapon_events: int = 0
    require_load_version: bool = False
    revision_patch: ScenePatch | None = None
    revision_plan: Plan | None = None


def build_cases() -> list[EvalCase]:
    l4_metadata = MetadataRequest(
        title="L4-双机反舰协同",
        missionGoal="红方双机编队在900秒内探测蓝方驱逐舰并在60km内通过脚本控制发射反舰武器，且红方至少一架生存",
        successCriteria=[
            "建立对 blue_ddg 的探测跟踪",
            "WSF_SCRIPT_PROCESSOR 记录发射日志 WEAPON_LAUNCH",
            "events.evt 记录武器事件",
        ],
        deployment=[
            dict(
                name="red_lead",
                side="red",
                archetype="air",
                type="J-16",
                speedMps=250,
                sensors="有源相控阵雷达",
                weapons="鹰击-83 x4",
                role="反舰长机",
                behavior="每10秒检查航迹，探测到 blue_ddg 且距离小于60km时发射反舰导弹并打印 WEAPON_LAUNCH",
                engagement={"action": "反舰打击", "targetName": "blue_ddg", "weapon": "鹰击-83", "launchRangeKm": 60},
                route=[
                    dict(lat=30.0, lon=122.0, altM=5000, type="IP", label="起飞点S"),
                    dict(lat=30.25, lon=122.4, altM=5000, type="TurnPoint", label="突防点P1"),
                    dict(lat=30.45, lon=122.8, altM=5000, type="TARGET", label="发射阵位P2"),
                ],
            ),
            dict(
                name="red_wing",
                side="red",
                archetype="air",
                type="J-16",
                speedMps=250,
                sensors="有源相控阵雷达",
                weapons="鹰击-83 x2",
                role="反舰僚机",
                behavior="随长机编队前出并提供探测协同",
                engagement={"action": "协同打击", "targetName": "blue_ddg", "weapon": "鹰击-83"},
                route=[
                    dict(lat=29.98, lon=122.02, altM=5000, type="IP"),
                    dict(lat=30.23, lon=122.42, altM=5000, type="TurnPoint"),
                    dict(lat=30.43, lon=122.82, altM=5000, type="TARGET"),
                ],
            ),
            dict(
                name="blue_ddg",
                side="blue",
                archetype="ship",
                type="DDG",
                position="30.6,123.1/0m",
                stationary=True,
                sensors="SPY-1D防空雷达",
                weapons="SM-6 x8",
                role="区域防空舰",
            ),
        ],
        areas=[
            dict(name="发射阵位区", kind="发射区", position="30.45,122.8", shape="圆形", size="半径 15 km"),
        ],
    )
    l4_plan = Plan(
        title="L4-双机反舰协同方案",
        strategy="高空双机协同反舰突防",
        intent="红方双机沿北东航线抵近至60km发射阵位，长机通过WSF_SCRIPT_PROCESSOR触发武器发射",
        constraints="严格保持权威Meta-data中的平台名称、阵营与坐标；仿真时长1200秒；开启event_output记录全部事件",
        tasks=[
            dict(name="编队前出探测", goal="red_lead 与 red_wing 沿航线前出并探测 blue_ddg", phase="突防", platform="red_lead"),
            dict(name="脚本控制发弹", goal="探测到 blue_ddg 且距离<60km时发射反舰导弹并打印 WEAPON_LAUNCH", phase="拦截", platform="red_lead"),
        ],
    )

    return [
        EvalCase(
            code="L1",
            name="单站定时监控",
            level="简单 · 基线",
            description="静态白方站 + WSF_SCRIPT_PROCESSOR 每 20 秒打印时间与位置（120 秒）",
            metadata=MetadataRequest(
                title="L1-单站定时监控",
                missionGoal="中立监测站 station_1 每 20 秒输出一次仿真时间与位置日志",
                successCriteria=["scenario_check.exe 通过", "mission.exe 正常完成 120 秒", "stdout 包含 STATION_TICK"],
                deployment=[
                    dict(
                        name="station_1",
                        side="white",
                        archetype="ground",
                        position="31.0,122.0/50m",
                        stationary=True,
                        role="定时监测站",
                        behavior="每20秒打印 STATION_TICK、当前仿真时间与平台经纬度",
                    )
                ],
                areas=[],
            ),
            plan=Plan(
                title="L1-单站定时监控计划",
                strategy="定时脚本采样",
                intent="建立最小模块化 WSF 工程并验证 WSF_SCRIPT_PROCESSOR 定时执行",
                constraints="仿真时长 120 秒，严格使用 Meta-data 坐标",
                tasks=[
                    dict(name="编写脚本处理器", goal="每 20 秒打印包含 STATION_TICK 的状态行", phase="监控", platform="station_1")
                ],
            ),
            instruction=(
                "请根据当前元数据和计划编写模块化多文件 WSF 工程（如 scenario.txt、platforms/、processors/、config/），"
                "仿真时长 120 秒。为 station_1 配置 WSF_SCRIPT_PROCESSOR，每 20 秒使用 writeln 打印包含 "
                "STATION_TICK、TIME_NOW 和平台位置的日志。写完后调用 finish_project 校验并自动调用 run_simulation 运行 mission.exe。"
            ),
            expect_stdout="STATION_TICK",
            min_stdout_hits=4,
        ),
        EvalCase(
            code="L2",
            name="双平台巡逻探测",
            level="简单 · 机动探测",
            description="蓝方巡逻机沿 3 点航线机动并用传感器探测红方静止舰船（600 秒）",
            metadata=MetadataRequest(
                title="L2-双平台巡逻探测",
                missionGoal="蓝方巡逻机 blue_patrol 沿既定航线飞行并成功探测建立对 red_ship 的跟踪",
                successCriteria=["events.evt 出现 SENSOR_TRACK_INITIATED", "平台无非预期损毁"],
                deployment=[
                    dict(
                        name="blue_patrol",
                        side="blue",
                        archetype="air",
                        speedMps=200,
                        sensors="对海搜索传感器",
                        role="海上巡逻机",
                        route=[
                            dict(lat=30.0, lon=122.0, altM=5000, type="IP"),
                            dict(lat=30.2, lon=122.2, altM=5000, type="TurnPoint"),
                            dict(lat=30.4, lon=122.4, altM=5000, type="TARGET"),
                        ],
                    ),
                    dict(
                        name="red_ship",
                        side="red",
                        archetype="ship",
                        position="30.35,122.35/0m",
                        stationary=True,
                        role="海上目标舰",
                    ),
                ],
                areas=[dict(name="巡逻区", kind="巡逻区", position="30.35,122.35", size="半径 25 km")],
            ),
            plan=Plan(
                title="L2-巡逻探测计划",
                strategy="沿航线持续对海搜索",
                intent="blue_patrol 沿航线飞行并对 red_ship 建立持续传感器跟踪",
                constraints="仿真时长 600 秒；开启 event_output 输出 events.evt",
                tasks=[
                    dict(name="巡逻探测", goal="探测并跟踪 red_ship", phase="警戒", platform="blue_patrol")
                ],
            ),
            instruction=(
                "请根据当前元数据和计划编写模块化多文件 WSF 工程，仿真时长 600 秒。"
                "为 blue_patrol 配置 WSF_AIR_MOVER、对应航线与搜索传感器（并配一个 WSF_SCRIPT_PROCESSOR 定时输出 PATROL_STATUS），"
                "为 red_ship 配置红方海面静止平台，确保能产生 SENSOR_TRACK_INITIATED 探测事件。"
                "完成后调用 finish_project 校验并自动调用 run_simulation 运行 mission.exe。"
            ),
            expect_stdout="PATROL_STATUS",
            min_stdout_hits=1,
            min_detections=1,
        ),
        EvalCase(
            code="L3",
            name="脚本动态改航",
            level="中等 · 动态脚本 API",
            description="WSF_SCRIPT_PROCESSOR 检查航迹，发现目标后打印 TARGET_DETECTED 并动态转向目标（900 秒）",
            metadata=MetadataRequest(
                title="L3-脚本动态改航",
                missionGoal="蓝方侦察机 blue_recon 在飞行中一旦探测到 red_target，立即打印 TARGET_DETECTED 并动态转向飞向目标",
                successCriteria=["探测到 red_target", "stdout 输出 TARGET_DETECTED", "脚本触发转向指令"],
                deployment=[
                    dict(
                        name="blue_recon",
                        side="blue",
                        archetype="air",
                        speedMps=220,
                        sensors="对海搜索传感器",
                        role="动态侦察机",
                        behavior="每10秒检查 MasterTrackList，发现 red_target 时打印 TARGET_DETECTED 并调用 GoToLocation 转向目标",
                        route=[
                            dict(lat=30.0, lon=122.0, altM=6000, type="IP"),
                            dict(lat=30.8, lon=122.0, altM=6000, type="TARGET"),
                        ],
                    ),
                    dict(
                        name="red_target",
                        side="red",
                        archetype="ship",
                        position="30.3,122.35/0m",
                        stationary=True,
                        role="海上目标舰",
                    ),
                ],
                areas=[],
            ),
            plan=Plan(
                title="L3-脚本动态改航计划",
                strategy="感知触发转向",
                intent="验证通过 WSF_SCRIPT_PROCESSOR 实时读取航迹并动态改变平台航向",
                constraints="仿真时长 900 秒；不确定的脚本 API 先用 lookup_reference 查 afsim_doc/afsim_demos",
                tasks=[
                    dict(name="发现并转向", goal="探测到 red_target 后输出 TARGET_DETECTED 并执行转向", phase="侦察", platform="blue_recon")
                ],
            ),
            instruction=(
                "请编写模块化多文件 WSF 工程，仿真时长 900 秒。要求为 blue_recon 编写 WSF_SCRIPT_PROCESSOR，"
                "每 10 秒检查当前航迹列表（不确定 API 写法时务必先用 lookup_reference 查阅 afsim_doc 或 afsim_demos 中的 "
                "MasterTrackList / WsfLocalTrack / GoToLocation 示例），一旦发现 red_target 即在 stdout 打印 "
                "TARGET_DETECTED 及斜距，并命令 blue_recon 转向飞向该目标。完成后调用 finish_project 校验并自动调用 run_simulation 运行。"
            ),
            expect_stdout="TARGET_DETECTED",
            min_stdout_hits=1,
            min_detections=1,
        ),
        EvalCase(
            code="L4",
            name="双机反舰协同与发弹",
            level="复杂 · 多平台武器交战",
            description="红方双机 + 蓝方驱逐舰，雷达/武器/效应器配置 + 脚本按 60km 阈值控制发弹（1200 秒）",
            metadata=l4_metadata,
            plan=l4_plan,
            instruction=(
                "请根据当前元数据和计划编写优雅、模块化的多文件 WSF 工程（分层组织 platforms/、sensors/、weapons/、processors/、scenario/、config/），"
                "仿真时长 1200 秒。配置红方双机 red_lead、red_wing（配搜索传感器与反舰武器）和蓝方驱逐舰 blue_ddg（配防空传感器与防空武器）。"
                "为 red_lead 编写 WSF_SCRIPT_PROCESSOR：当探测到 blue_ddg 且距离小于 60 km 时调用武器发射接口并在 stdout 打印 WEAPON_LAUNCH 及距离。"
                "武器和脚本语法不确定时，务必先用 lookup_reference 查阅本地 afsim_doc 和 afsim_demos 中的真实示例。"
                "完成后调用 finish_project 通过 scenario_check.exe 校验，再调用 run_simulation 自动运行 mission.exe。"
            ),
            expect_stdout="WEAPON_LAUNCH",
            min_stdout_hits=1,
            min_detections=1,
            min_weapon_events=1,
        ),
        EvalCase(
            code="L5",
            name="基于已有版本的增量修订",
            level="复杂 · 版本维护与迭代",
            description="使用 load_version 载入旧版 WSF 工程，增量改为低空南侧迂回航线与 45km 脚本阈值并重跑",
            metadata=l4_metadata,
            plan=l4_plan,
            revision_patch=ScenePatch(
                upsertPlatforms=[
                    dict(
                        name="red_lead",
                        behavior="低空500m南侧迂回，探测到 blue_ddg 且距离小于45km时打印 REVISED_LAUNCH_45KM 并触发动作",
                        engagement={"action": "低空反舰打击", "targetName": "blue_ddg", "weapon": "鹰击-83", "launchRangeKm": 45},
                        route=[
                            dict(lat=30.0, lon=122.0, altM=500, type="IP", label="起飞点S"),
                            dict(lat=30.15, lon=122.75, altM=500, type="TurnPoint", label="南侧迂回点"),
                            dict(lat=30.45, lon=122.8, altM=500, type="TARGET", label="发射阵位P2"),
                        ],
                    ),
                    dict(
                        name="red_wing",
                        route=[
                            dict(lat=29.98, lon=122.02, altM=500, type="IP"),
                            dict(lat=30.13, lon=122.77, altM=500, type="TurnPoint"),
                            dict(lat=30.43, lon=122.82, altM=500, type="TARGET"),
                        ],
                    ),
                ],
                changeSummary="第2轮迭代：改低空500m南侧迂回航线，缩短触发阈值至45km",
                source="revision",
            ),
            revision_plan=Plan(
                title="L5-低空南侧迂回修订方案",
                strategy="低空南侧迂回 + 45km近距触发",
                intent="保留原多文件工程结构，仅增量调整红方双机航线高度至500m并更新脚本触发阈值至45km",
                constraints="必须先调用 load_version 载入旧版本再用 edit_file 修改，不得丢弃原模块划分",
                revisionNotes="上轮高空直飞暴露过早，本轮改为500m低空南侧迂回并调整触发距离为45km",
                tasks=[
                    dict(name="增量修改航线与脚本", goal="更新高度为500m、航点南移，并将脚本阈值改为45km、日志标识改为 REVISED_LAUNCH_45KM", phase="修订", platform="red_lead")
                ],
            ),
            instruction=(
                "请先调用 load_version 载入上一轮已发布的 WSF 版本（scenarioId={base_scenario_id}），"
                "再用 read_file 和 edit_file 在保留原有模块化文件结构的前提下做增量修改："
                "1) 将 red_lead 和 red_wing 的航线按最新 Meta-data 改为低空 500 m 南侧迂回航线；"
                "2) 将 red_lead 的 WSF_SCRIPT_PROCESSOR 距离阈值由 60 km 调整为 45 km，并把触发日志关键字改为 REVISED_LAUNCH_45KM。"
                "修改后调用 finish_project 校验并另存为新版本，再自动调用 run_simulation 运行 mission.exe。"
            ),
            expect_stdout="REVISED_LAUNCH_45KM",
            min_stdout_hits=1,
            min_detections=1,
            require_load_version=True,
        ),
    ]


class EvalTracer(AsyncCallbackHandler):
    """Non-invasive LangChain callback that tracks tool counts, syntax retries, trace and draft snapshot."""

    def __init__(self, trace_path: Path, draft_snapshot_dir: Path | None = None):
        self.trace_path = trace_path
        self.draft_snapshot_dir = draft_snapshot_dir
        self.calls: Counter[str] = Counter()
        self.check_failures = 0
        self.tool_errors = 0
        self._active: dict[str, tuple[str, float]] = {}

    def _append(self, entry: dict[str, Any]):
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_path.open("a", encoding="utf8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _parse_args(self, input_str: Any, inputs: Any) -> dict[str, Any] | None:
        if isinstance(inputs, dict):
            return inputs
        if isinstance(input_str, dict):
            return input_str
        if isinstance(input_str, str):
            for parser in (json.loads, ast.literal_eval):
                try:
                    parsed = parser(input_str)
                    if isinstance(parsed, dict):
                        return parsed
                except (ValueError, SyntaxError):
                    pass
        return None

    def _safe_snapshot_path(self, rel_path: str) -> Path | None:
        if not self.draft_snapshot_dir or not rel_path:
            return None
        parts = rel_path.replace("\\", "/").split("/")
        if any(p in ("", ".", "..") or ":" in p or "\x00" in p for p in parts):
            return None
        root = self.draft_snapshot_dir.resolve()
        target = root.joinpath(*parts).resolve()
        if not target.is_relative_to(root):
            return None
        return target

    def _mirror_draft(self, tool_name: str, args: dict[str, Any] | None):
        if not self.draft_snapshot_dir or not args or tool_name not in ("write_file", "edit_file", "remove_file"):
            return
        try:
            target = self._safe_snapshot_path(str(args.get("path", "")))
            if target is None:
                return
            if tool_name == "write_file":
                content = args.get("content")
                if isinstance(content, str):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf8")
            elif tool_name == "edit_file":
                old, new = args.get("old"), args.get("new")
                if target.is_file() and isinstance(old, str) and isinstance(new, str) and old:
                    text = target.read_text(encoding="utf8")
                    if text.count(old) == 1:
                        target.write_text(text.replace(old, new, 1), encoding="utf8")
            elif tool_name == "remove_file":
                if target.is_file():
                    target.unlink()
        except OSError:
            pass

    async def on_tool_start(self, serialized, input_str, *, run_id=None, inputs=None, **kwargs):
        name = (serialized or {}).get("name") or "unknown"
        self.calls[name] += 1
        self._mirror_draft(name, self._parse_args(input_str, inputs))
        key = str(run_id or len(self._active))
        self._active[key] = (name, time.monotonic())
        self._append(
            {
                "event": "tool_start",
                "tool": name,
                "inputPreview": str(input_str)[:240],
                "ts": datetime.now().isoformat(timespec="seconds"),
            }
        )

    async def on_tool_end(self, output, *, run_id=None, **kwargs):
        key = str(run_id or "")
        name, started = self._active.pop(key, ("unknown", time.monotonic()))
        text = getattr(output, "content", str(output))
        failed = False
        if isinstance(text, str):
            if "语法校验失败" in text:
                self.check_failures += 1
                failed = True
            elif '"ok":false' in text or '"ok": false' in text:
                self.tool_errors += 1
                failed = True
        self._append(
            {
                "event": "tool_end",
                "tool": name,
                "elapsedSec": round(time.monotonic() - started, 2),
                "failed": failed,
                "outputPreview": str(text)[:320],
            }
        )

    async def on_tool_error(self, error, *, run_id=None, **kwargs):
        key = str(run_id or "")
        name, started = self._active.pop(key, ("unknown", time.monotonic()))
        self.tool_errors += 1
        self._append(
            {
                "event": "tool_error",
                "tool": name,
                "elapsedSec": round(time.monotonic() - started, 2),
                "error": str(error)[:300],
            }
        )


async def seed_l5_baseline(project: Project) -> str:
    """Publish a clean multi-file baseline WSF version so L5 can run standalone."""
    draft_dir = project.file("drafts", "seed-l5")
    draft_dir.mkdir(parents=True, exist_ok=True)
    draft = Draft(project, draft_dir)
    draft.write(
        "scenario.txt",
        "include_once zones/zones.txt\ninclude_once platforms/types.txt\ninclude_once scenario/deployment.txt\ninclude_once config/run.txt\n",
    )
    draft.write(
        "zones/zones.txt",
        "\n".join(
            [
                "# 发射阵位区",
                "zone launch_zone",
                "   circular",
                "   position 30:27:00n 122:48:00e",
                "   maximum_radius 15 km",
                "end_zone",
                "",
            ]
        ),
    )
    draft.write(
        "platforms/types.txt",
        "\n".join(
            [
                "platform_type RED_STRIKE WSF_PLATFORM",
                "   side red",
                "   mover WSF_AIR_MOVER",
                "      maximum_radial_acceleration 150 g",
                "      maximum_linear_acceleration 150 g",
                "   end_mover",
                "   sensor search_radar WSF_GEOMETRIC_SENSOR",
                "      ignore_same_side",
                "      frame_time 5 sec",
                "      reports_location",
                "      on",
                "      track_quality 0.8",
                "      internal_link data_mgr",
                "   end_sensor",
                "   processor data_mgr WSF_TRACK_PROCESSOR",
                "      purge_interval 60 sec",
                "      on",
                "   end_processor",
                "   processor strike_ctrl WSF_SCRIPT_PROCESSOR",
                "      update_interval 10 sec",
                "      script_variables",
                "         double launchRangeM = 60000.0;",
                "         bool launched = false;",
                "      end_script_variables",
                "      on_update",
                "         if (!launched) {",
                "            foreach (WsfLocalTrack trk in PLATFORM.MasterTrackList()) {",
                '               if (trk.TargetName() == "blue_ddg") {',
                "                  double dist = PLATFORM.SlantRangeTo(trk);",
                "                  if (dist <= launchRangeM) {",
                '                     writeln("WEAPON_LAUNCH time=", TIME_NOW, " dist_m=", dist);',
                "                     launched = true;",
                "                  }",
                "               }",
                "            }",
                "         }",
                "      end_on_update",
                "   end_processor",
                "end_platform_type",
                "",
                "platform_type BLUE_DDG WSF_PLATFORM",
                "   side blue",
                "   mover WSF_SURFACE_MOVER",
                "   end_mover",
                "end_platform_type",
                "",
            ]
        ),
    )
    draft.write(
        "scenario/deployment.txt",
        "\n".join(
            [
                "platform red_lead RED_STRIKE",
                "   side red",
                "   route",
                "      position 30:00:00n 122:00:00e altitude 5000 m msl",
                "         speed 486 kts",
                "      position 30:15:00n 122:24:00e altitude 5000 m msl",
                "         speed 486 kts",
                "      position 30:27:00n 122:48:00e altitude 5000 m msl",
                "         speed 486 kts",
                "   end_route",
                "end_platform",
                "",
                "platform red_wing RED_STRIKE",
                "   side red",
                "   route",
                "      position 29:58:48n 122:01:12e altitude 5000 m msl",
                "         speed 486 kts",
                "      position 30:13:48n 122:25:12e altitude 5000 m msl",
                "         speed 486 kts",
                "      position 30:25:48n 122:49:12e altitude 5000 m msl",
                "         speed 486 kts",
                "   end_route",
                "end_platform",
                "",
                "platform blue_ddg BLUE_DDG",
                "   side blue",
                "   position 30:36:00n 123:06:00e altitude 0 m msl",
                "end_platform",
                "",
            ]
        ),
    )
    draft.write(
        "config/run.txt",
        "random_seed 1\nevent_output\n   file events.evt\n   enable all\nend_event_output\nend_time 1200 sec\n",
    )
    published = await draft.publish("L5基线版本")
    if not published.get("ok"):
        raise RuntimeError(f"L5 基线工程发布失败: {published}")
    return published["scenarioId"]


def evaluate_outcome(case: EvalCase, row: dict[str, Any]) -> tuple[str, list[str]]:
    reasons = []
    if row.get("exception"):
        return "ERROR", [row["exception"]]
    if not row["published"]:
        reasons.append("未成功发布 WSF 版本")
    if row["checkStatus"] not in ("passed", "not_configured"):
        reasons.append(f"语法校验状态异常: {row['checkStatus']}")
    if row["runStatus"] != "succeeded" or row["exitCode"] != 0:
        reasons.append(f"仿真未成功: status={row['runStatus']}, exit={row['exitCode']}")
    if case.min_detections and row["detections"] < case.min_detections:
        reasons.append(f"探测数不足: {row['detections']} < {case.min_detections}")
    if case.min_weapon_events and row["weaponEvents"] < case.min_weapon_events:
        reasons.append(f"武器事件不足: {row['weaponEvents']} < {case.min_weapon_events}")
    if case.min_stdout_hits and row["stdoutHits"] < case.min_stdout_hits:
        reasons.append(f"脚本日志命中不足 ({case.expect_stdout}): {row['stdoutHits']} < {case.min_stdout_hits}")
    if case.require_load_version and row["toolCalls"].get("load_version", 0) < 1:
        reasons.append("未调用 load_version 载入旧版本")
    if case.metadata.areas and row.get("zonesFound", 0) < len(case.metadata.areas):
        reasons.append(f"区域对齐不足: WSF zone {row.get('zonesFound', 0)} < Meta-data 区域 {len(case.metadata.areas)}")
    if not reasons:
        return "PASS", ["全部量化验收项通过"]
    if row["published"] and row["runStatus"] == "succeeded":
        return "PARTIAL", reasons
    return "FAIL", reasons


async def run_one_case(
    base_settings: Settings,
    model: ChatOpenAI | None,
    out_dir: Path,
    case: EvalCase,
    *,
    use_reference: bool,
    dry_run: bool,
) -> dict[str, Any]:
    case_root = out_dir / case.code
    env = dict(base_settings.env)
    env["AFSIM_WINDOWS_RUN_DIR"] = str(case_root / "staging")
    env["AFSIM_REQUIRE_RUN_APPROVAL"] = "0"
    project = Project(Settings(case_root, env), "eval", case.code.lower())

    create_metadata(project, case.metadata)
    save_plan(project, case.plan)

    instruction = case.instruction
    base_scenario_id = None
    if case.require_load_version:
        base_scenario_id = await seed_l5_baseline(project)
        if case.revision_patch is not None:
            update_metadata(project, case.revision_patch)
        if case.revision_plan is not None:
            save_plan(project, case.revision_plan)
        instruction = instruction.format(base_scenario_id=base_scenario_id)

    if dry_run:
        return {
            "code": case.code,
            "name": case.name,
            "level": case.level,
            "grade": "DRY_RUN",
            "reasons": ["预置 Meta-data 与 Plan 就绪（未调用模型）"],
            "elapsedSec": 0.0,
            "published": False,
            "scenarioId": base_scenario_id,
            "files": [],
            "filesCount": 0,
            "checkStatus": "dry_run",
            "checkFailures": 0,
            "runStatus": "dry_run",
            "exitCode": None,
            "afsimVersion": None,
            "detections": 0,
            "weaponEvents": 0,
            "platformsLost": 0,
            "zonesFound": 0,
            "areasExpected": len(case.metadata.areas),
            "stdoutHits": 0,
            "stdoutSamples": [],
            "lookupRefCalls": 0,
            "skillCalls": 0,
            "toolCalls": {},
            "exception": None,
            "artifactDir": str(case_root / "workspace"),
            "tracePath": str(case_root / "trace.jsonl"),
        }

    trace_path = case_root / "trace.jsonl"
    draft_snapshot_dir = case_root / "draft_snapshot"
    tracer = EvalTracer(trace_path, draft_snapshot_dir=draft_snapshot_dir)
    runnable = author_agent(model, project, HERE if use_reference else None)["runnable"]
    started = time.monotonic()
    receipt: dict[str, Any] = {}
    exc_text: str | None = None
    try:
        result = await runnable.ainvoke(
            {"messages": [HumanMessage(content=instruction)]},
            config={
                "configurable": {"thread_id": f"eval-{case.code}"},
                "callbacks": [tracer],
                "recursion_limit": 100,
            },
        )
        receipt = result.get("structured_response") or {}
    except Exception as exc:  # noqa: BLE001
        exc_text = f"{type(exc).__name__}: {exc}"
    elapsed = round(time.monotonic() - started, 1)

    run = receipt.get("run") or {}
    summary = (run.get("summary") or {}).get("summary") or {}
    stdout_hits = 0
    stdout_samples: list[str] = []
    if run.get("runId") and case.expect_stdout:
        try:
            log = read_run_log(project, run["runId"], stream="stdout", query=case.expect_stdout, limit=5)
            stdout_hits = log.get("matchedLines", 0)
            stdout_samples = log.get("lines", [])[:3]
        except ValueError:
            pass

    row: dict[str, Any] = {
        "code": case.code,
        "name": case.name,
        "level": case.level,
        "elapsedSec": elapsed,
        "published": bool(receipt.get("ok")),
        "scenarioId": receipt.get("scenarioId"),
        "baseScenarioId": base_scenario_id,
        "files": receipt.get("files") or [],
        "filesCount": len(receipt.get("files") or []),
        "checkStatus": (receipt.get("check") or {}).get("status"),
        "checkFailures": tracer.check_failures,
        "runStatus": run.get("status"),
        "exitCode": run.get("exitCode"),
        "afsimVersion": run.get("afsimVersion"),
        "detections": summary.get("detections", 0),
        "weaponEvents": summary.get("weaponEvents", 0),
        "platformsLost": summary.get("platformsLost", 0),
        "zonesFound": (receipt.get("alignment") or {}).get("zonesFound", 0),
        "areasExpected": len(case.metadata.areas),
        "stdoutHits": stdout_hits,
        "stdoutSamples": stdout_samples,
        "lookupRefCalls": tracer.calls.get("lookup_reference", 0),
        "skillCalls": tracer.calls.get("read_skill", 0) + tracer.calls.get("list_skill_files", 0),
        "toolCalls": dict(tracer.calls),
        "error": receipt.get("error") or run.get("error"),
        "exception": exc_text,
        "artifactDir": str(case_root / "workspace"),
        "draftSnapshotDir": str(draft_snapshot_dir) if draft_snapshot_dir.is_dir() else "",
        "tracePath": str(trace_path),
    }
    grade, reasons = evaluate_outcome(case, row)
    row["grade"] = grade
    row["reasons"] = reasons
    return row


def render_markdown_report(meta: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    passed = sum(1 for r in rows if r["grade"] == "PASS")
    lines = [
        "# afsim-agent 隔离能力评估报告",
        "",
        f"- **时间**：{meta['timestamp']}",
        f"- **模型**：`{meta['model']}`",
        f"- **接口地址**：`{meta['baseUrl']}`",
        f"- **温度 / 超时**：`{meta['temperature']}` / `{meta['timeout']}s`",
        f"- **本地文档/Demo检索**：`{'开启' if meta['useReference'] else '关闭'}`",
        f"- **通过统计**：**{passed} / {len(rows)} PASS**",
        "",
        "## 汇总评分表",
        "",
        "| 用例 | 难度 | 结果 | 耗时(s) | 文件数 | 区域对齐 | 语法校验 | 校验重试 | 仿真状态 / Exit | 探测 | 武器事件 | 脚本日志命中 | Skill | 文档检索 |",
        "| --- | --- | --- | ---: | ---: | :---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in rows:
        run_cell = f"{r['runStatus'] or '—'} / {r['exitCode'] if r['exitCode'] is not None else '—'}"
        zone_cell = f"{r.get('zonesFound', 0)}/{r.get('areasExpected', 0)}"
        lines.append(
            f"| {r['code']} {r['name']} | {r['level']} | **{r['grade']}** | {r['elapsedSec']} | "
            f"{r['filesCount']} | {zone_cell} | {r['checkStatus'] or '—'} | {r['checkFailures']} | {run_cell} | "
            f"{r['detections']} | {r['weaponEvents']} | {r['stdoutHits']} | {r.get('skillCalls', 0)} | {r['lookupRefCalls']} |"
        )
    lines.extend(["", "## 逐项详情与人工审查路径", ""])
    for r in rows:
        lines.append(f"### {r['code']} · {r['name']}（{r['grade']}）")
        lines.append(f"- **判定说明**：{'；'.join(r['reasons'])}")
        if r.get("error"):
            lines.append(f"- **回执/运行错误**：`{r['error']}`")
        if r.get("exception"):
            lines.append(f"- **执行异常**：`{r['exception']}`")
        lines.append(f"- **工具调用统计**：`{json.dumps(r['toolCalls'], ensure_ascii=False)}`")
        if r.get("files"):
            lines.append(f"- **生成 WSF 文件**：`{', '.join(r['files'])}`")
        if r.get("stdoutSamples"):
            lines.append("- **脚本日志抽样**：")
            for sample in r["stdoutSamples"]:
                lines.append(f"  - `{sample}`")
        lines.append(f"- **产物目录**：`{r['artifactDir']}`")
        if r.get("draftSnapshotDir"):
            lines.append(f"- **草稿快照**：`{r['draftSnapshotDir']}`")
        lines.append(f"- **调用轨迹**：`{r['tracePath']}`")
        lines.append("")
    return "\n".join(lines)


def select_cases(spec: str) -> list[EvalCase]:
    all_cases = build_cases()
    if spec.strip().lower() == "all":
        return all_cases
    wanted = [item.strip().upper() for item in spec.split(",") if item.strip()]
    by_code = {c.code: c for c in all_cases}
    unknown = [code for code in wanted if code not in by_code]
    if unknown:
        raise ValueError(f"未知用例编号: {', '.join(unknown)}（可选: {', '.join(by_code)}）")
    return [by_code[code] for code in wanted]


def parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="独立压测 afsim-agent 在小模型下的 WSF 编写、查文档、校验与运行能力")
    parser.add_argument("--cases", default="all", help="要运行的用例，如 L1,L2 或 all（默认 all）")
    parser.add_argument("--model", default="", help="覆盖 AFSIM_MODEL，例如 Qwen2.5-27B-Instruct")
    parser.add_argument("--base-url", default="", help="覆盖 OPENAI_BASE_URL，例如 http://127.0.0.1:8000/v1")
    parser.add_argument("--api-key", default="", help="覆盖 OPENAI_API_KEY（本地免鉴权可留空）")
    parser.add_argument("--temperature", type=float, default=0.0, help="采样温度，默认 0.0 便于横向对比")
    parser.add_argument("--timeout", type=int, default=180, help="单次模型请求超时秒数，默认 180")
    parser.add_argument("--no-reference", action="store_true", help="关闭 afsim-reference 文档/Demo检索（用于消融对比）")
    parser.add_argument("--out-dir", default="", help="自定义报告与产物输出目录，默认 test_output/afsim_eval/<时间戳>")
    parser.add_argument("--list", action="store_true", help="列出全部内置阶梯用例并退出")
    parser.add_argument("--dry-run", action="store_true", help="仅验证用例预置与报告生成，不调用真实大模型")
    return parser.parse_args(argv)


async def run_suite(args) -> Path:
    cases = select_cases(args.cases)
    settings = Settings.load()
    base_url = args.base_url.strip() or settings.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
    api_key = args.api_key.strip() or settings.get(
        "OPENAI_API_KEY", "local" if args.base_url or settings.get("OPENAI_BASE_URL") else ""
    )
    model_name = args.model.strip() or settings.get("AFSIM_MODEL", settings.get("B4_MODEL", "gpt-5-mini"))
    if not args.dry_run and not api_key:
        raise ValueError("请配置 OPENAI_API_KEY 或通过 --base-url 指定本地兼容模型地址")

    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", model_name).strip("_")[:40] or "model"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (HERE.parent / "test_output" / "afsim_eval" / f"{stamp}_{slug}")
    out_dir.mkdir(parents=True, exist_ok=True)

    model = (
        None
        if args.dry_run
        else ChatOpenAI(
            model=model_name,
            api_key=api_key,
            base_url=base_url,
            temperature=args.temperature,
            use_responses_api=False,
            max_retries=2,
            timeout=args.timeout,
        )
    )
    use_reference = not args.no_reference
    rows = []
    for case in cases:
        print(f"\n=== [{case.code}] {case.name} ({case.level}) | model={model_name} ===")
        row = await run_one_case(settings, model, out_dir, case, use_reference=use_reference, dry_run=args.dry_run)
        rows.append(row)
        print(
            f"-> {row['grade']} | {row['elapsedSec']}s | files={row['filesCount']} | "
            f"check={row['checkStatus']} (retries={row['checkFailures']}) | "
            f"run={row['runStatus']} (exit={row['exitCode']}) | "
            f"det={row['detections']} wep={row['weaponEvents']} logHits={row['stdoutHits']} ref={row['lookupRefCalls']}"
        )
        if row["grade"] != "PASS":
            print("   原因:", "；".join(row["reasons"]))

    meta = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "model": model_name,
        "baseUrl": base_url,
        "temperature": args.temperature,
        "timeout": args.timeout,
        "useReference": use_reference,
        "dryRun": args.dry_run,
    }
    write_json(out_dir / "report.json", {"meta": meta, "results": rows})
    (out_dir / "report.md").write_text(render_markdown_report(meta, rows), encoding="utf8")
    print(f"\n评估完成：\n- Markdown 报告: {out_dir / 'report.md'}\n- JSON 明细:     {out_dir / 'report.json'}")
    return out_dir


def main(argv: list[str] | None = None):
    args = parse_args(argv)
    if args.list:
        for case in build_cases():
            print(f"{case.code}  [{case.level}]  {case.name} — {case.description}")
        return
    asyncio.run(run_suite(args))


if __name__ == "__main__":
    main()
