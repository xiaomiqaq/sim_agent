"""End-to-end official WSF_SENSOR_COVERAGE workflow test (Meta-data -> Plan -> afsim-agent -> mission.exe -> analysis-agent)."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from .afsim_agent import author_agent
from .analysis_agent import analysis_agent
from .eval_afsim_agent import EvalTracer
from .scenario import Area, Platform, Waypoint
from .storage import HERE, Project, Settings, configured
from .tools import MetadataRequest, Plan, Task, create_metadata, save_plan


async def run_e2e() -> Path:
    settings = Settings.load()
    base_url = settings.get("OPENAI_BASE_URL")
    api_key = settings.get("OPENAI_API_KEY", "local" if base_url else "")
    model_id = settings.get("AFSIM_MODEL", settings.get("B4_MODEL", "gpt-5-mini"))
    raw_exe = settings.get("AFSIM_MISSION_EXE")
    mission_exe = str(configured(raw_exe)) if raw_exe else ""
    if not mission_exe or not Path(mission_exe).is_file():
        raise RuntimeError(f"AFSIM_MISSION_EXE 未配置或不存在：{raw_exe}")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = (HERE.parent / "test_output" / "coverage_e2e" / ts).resolve()
    ws_dir = out_dir / "workspace"
    ws_dir.mkdir(parents=True, exist_ok=True)

    env = {
        **settings.env,
        "AFSIM_MISSION_EXE": mission_exe,
        "AFSIM_WINDOWS_RUN_DIR": str(out_dir / "stage"),
        "AFSIM_REQUIRE_RUN_APPROVAL": "0",
        "AFSIM_REFERENCE_SEARCH": "1",
    }
    project = Project(Settings(ws_dir, env), "eval", "official-coverage-e2e")

    # 1. Stage: Initial authoritative Meta-data with analysisRequirements
    meta_req = MetadataRequest(
        title="侦察机区域探测覆盖率全流程评估",
        purpose="使用 C100217 sensor_coverage 插件评估侦察机按预设航线飞行对目标海域的探测覆盖率",
        missionGoal="评估蓝方侦察机 recon_1 按规划之字形航线飞行对 search_area 的传感器探测覆盖率，要求区域累计探测覆盖率 >= 70%。",
        successCriteria=[
            "工程使用 C100217.dll 的 sensor_coverage 插件（通过 configure_sensor_coverage）",
            "mission.exe 正常退出（exitCode == 0）且产出有效 coverage.json / coverage.csv",
            "区域累计覆盖率 cumulative_coverage >= 0.70",
        ],
        analysisRequirements=[
            {
                "type": "area_coverage",
                "metrics": ["cumulative_coverage", "time_average_coverage", "first_coverage_time_sec"],
                "provider": "c100217.sensor_coverage",
                "required": True,
                "note": "目标区域为 30.0N~30.5N, 122.0E~122.5E 的多边形矩形海域",
            }
        ],
        deployment=[
            Platform(
                name="recon_1",
                side="blue",
                type="RECON_AIRCRAFT",
                archetype="air",
                sensors="recon_sensor (WSF_GEOMETRIC_SENSOR, max_range 25 km, frame_time 2 s, ignore_same_side)",
                position="30:03:00n 122:03:00e / 6000 m",
                targetArea="search_area",
                speedMps=200.0,
                role="区域侦察",
                behavior="沿规划之字形航线以 200 m/s、6000 m 高度巡航扫描 search_area",
            )
        ],
        areas=[
            Area(
                name="search_area",
                kind="探测区",
                position="30.25,122.25",
                shape="矩形",
                size="55 km x 55 km（30.0N~30.5N, 122.0E~122.5E）",
            )
        ],
    )
    meta_res = create_metadata(project, meta_req)

    # 2. Stage: Simulated planner output with explicit 6-waypoint sweep route
    sweep_route = [
        Waypoint(lat=30.05, lon=122.05, altM=6000.0, type="IP", label="Sweep1-Start"),
        Waypoint(lat=30.05, lon=122.45, altM=6000.0, type="TurnPoint", label="Sweep1-End"),
        Waypoint(lat=30.25, lon=122.45, altM=6000.0, type="TurnPoint", label="Sweep2-Start"),
        Waypoint(lat=30.25, lon=122.05, altM=6000.0, type="TurnPoint", label="Sweep2-End"),
        Waypoint(lat=30.45, lon=122.05, altM=6000.0, type="TurnPoint", label="Sweep3-Start"),
        Waypoint(lat=30.45, lon=122.45, altM=6000.0, type="TARGET", label="Sweep3-End"),
    ]
    plan_res = save_plan(
        project,
        Plan(
            title="之字形三航带全覆盖扫描方案",
            intent="以 200 m/s 速度、6000 m 高度沿 3 条东西向平行航带覆盖 30.0N~30.5N / 122.0E~122.5E 目标区域",
            constraints="使用 AFSIM 官方 WSF_SENSOR_COVERAGE；仿真总时长 1000 sec；网格间隔 0.05 deg；不使用 C100217.dll",
            strategy="recon_1 执行 6 航点之字形往复扫描（3 条航带间距约 22 km < 传感器探测半径 25 km）",
            tasks=[
                Task(
                    phase="侦察",
                    name="之字形区域扫描",
                    goal="达成区域累计探测覆盖率 >= 70%",
                    platform="recon_1",
                    area="search_area",
                    start="0s",
                    end="1000s",
                    note="传感器最大探测距离 25 km，frame_time 2 s，网格目标类型 TARGET_PT 设为 side red",
                )
            ],
            sceneUpdates={
                "upsertPlatforms": [
                    {
                        "name": "recon_1",
                        "route": sweep_route,
                        "speedMps": 200.0,
                    }
                ],
                "changeSummary": "规划系统下发 6 航点之字形全覆盖扫描航线",
                "source": "plan",
            },
        ),
    )

    model = ChatOpenAI(
        model=model_id,
        api_key=api_key,
        base_url=base_url or "https://api.openai.com/v1",
        streaming=False,
        use_responses_api=False,
        temperature=0.0,
        max_retries=2,
        timeout=180,
    )

    # 3. Stage: afsim-agent authoring + direct mission.exe execution
    author_trace = out_dir / "author_trace.jsonl"
    author_tracer = EvalTracer(author_trace, draft_snapshot_dir=out_dir / "draft_snapshot")
    author_instruction = (
        "请根据当前权威 Meta-data（含 analysisRequirements）与规划方案，编写模块化多文件 WSF 工程：\n"
        "1. 必须先调用 read_module('c100217.sensor_coverage', section='config') 查看配置说明与参数 Schema。\n"
        "2. zones/zones.txt 中定义 search_area（polygonal lat_lon，四角 30:00:00n 122:00:00e ~ 30:30:00n 122:30:00e）。\n"
        "3. 为 recon_1 配置全部 6 个规划航点、速度 200 m/s、高度 6000 m msl，sensor recon_sensor 开启（on），maximum_range 25 km。\n"
        "4. 写好 scenario.txt 与其它文件后，调用 configure_sensor_coverage（platform='recon_1', sensor='recon_sensor', zone='search_area', sample_height_m=100, stop_sec=1000, latitude_interval_deg=0.05, longitude_interval_deg=0.05）。\n"
        "5. 顶层 end_time 设为 1000 sec（只需一条）。\n"
        "6. 调用 finish_project 保存，然后自动调用 run_simulation 运行 mission.exe。"
    )
    t0 = time.monotonic()
    author_runnable = author_agent(model, project, HERE)["runnable"]
    author_result = await author_runnable.ainvoke(
        {"messages": [HumanMessage(content=author_instruction)]},
        config={"configurable": {"thread_id": "e2e-author"}, "callbacks": [author_tracer], "recursion_limit": 100},
    )
    author_elapsed = round(time.monotonic() - t0, 1)
    author_receipt = author_result.get("structured_response") or {}
    run_record = author_receipt.get("run") or {}

    # Check Plugins Loaded in stdout.log
    plugins_line = ""
    has_c100217 = None
    has_wsf_cov = None
    if run_record.get("stdoutPath"):
        stdout_text = (project.workspace / run_record["stdoutPath"]).read_text("utf8", errors="replace")
        has_c100217 = "C100217.dll" in stdout_text
        has_wsf_cov = "wsf_coverage.dll" in stdout_text
        lines = stdout_text.splitlines()
        for idx, line in enumerate(lines):
            if "Plugins Loaded:" in line and idx + 1 < len(lines):
                plugins_line = lines[idx + 1].strip()
                break

    # 4. Stage: analysis-agent evaluation
    analyst_receipt = {}
    analyst_elapsed = 0.0
    if run_record.get("runId"):
        analyst_tracer = EvalTracer(out_dir / "analyst_trace.jsonl")
        t1 = time.monotonic()
        analyst_runnable = analysis_agent(model, project)["runnable"]
        analyst_result = await analyst_runnable.ainvoke(
            {
                "messages": [
                    HumanMessage(
                        content=f"请分析运行 {run_record['runId']} 的结果，重点依据 summary.coverage 判断是否达成区域累计探测覆盖率 >= 70% 的目标，并调用 save_analysis 保存结论。"
                    )
                ]
            },
            config={"configurable": {"thread_id": "e2e-analyst"}, "callbacks": [analyst_tracer], "recursion_limit": 40},
        )
        analyst_elapsed = round(time.monotonic() - t1, 1)
        analyst_receipt = analyst_result.get("structured_response") or {}

    cov = ((run_record.get("summary") or {}).get("coverage")) or {}
    payload = {
        "timestamp": ts,
        "model": model_id,
        "baseUrl": base_url,
        "sceneRef": plan_res.get("sceneRef") or meta_res.get("sceneRef"),
        "planPath": plan_res.get("planPath"),
        "authorElapsedSec": author_elapsed,
        "authorToolCalls": dict(author_tracer.calls),
        "authorReceipt": {
            "ok": author_receipt.get("ok"),
            "scenarioId": author_receipt.get("scenarioId"),
            "files": author_receipt.get("files"),
            "check": author_receipt.get("check"),
            "error": author_receipt.get("error"),
        },
        "run": {
            "runId": run_record.get("runId"),
            "status": run_record.get("status"),
            "exitCode": run_record.get("exitCode"),
            "durationMs": run_record.get("durationMs"),
            "afsimVersion": run_record.get("afsimVersion"),
            "error": run_record.get("error"),
            "stdoutPath": run_record.get("stdoutPath"),
            "modules": run_record.get("modules"),
        },
        "plugins": {
            "c100217Loaded": has_c100217,
            "wsfCoverageLoaded": has_wsf_cov,
            "pluginsLoadedLine": plugins_line,
        },
        "coverage": cov,
        "analystElapsedSec": analyst_elapsed,
        "analystReceipt": analyst_receipt,
    }
    (out_dir / "report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")

    md = "\n".join(
        [
            "# 官方 WSF_SENSOR_COVERAGE 全流程测试报告",
            "",
            f"- **时间**：{ts}",
            f"- **模型**：`{model_id}` (`{base_url}`)",
            f"- **Meta-data 版本**：`{payload['sceneRef']}`",
            f"- **规划版本**：`{payload['planPath']}`",
            f"- **WSF 版本**：`{author_receipt.get('scenarioId')}`（{len(author_receipt.get('files') or [])} 个文件）",
            f"- **运行状态**：`{run_record.get('status')}` / exitCode=`{run_record.get('exitCode')}` / duration=`{run_record.get('durationMs')}ms`",
            f"- **插件校验**：`C100217.dll` loaded = `{has_c100217}`，`wsf_coverage.dll` loaded = `{has_wsf_cov}`",
            f"- **覆盖率结果 (`summary.coverage`)**：`{json.dumps(cov, ensure_ascii=False)}`",
            f"- **分析结论 (`analysis-agent`)**：verdict=`{analyst_receipt.get('verdict')}`, shouldIterate=`{analyst_receipt.get('shouldIterate')}`",
            f"- **分析摘要**：{analyst_receipt.get('analysisSummary', '')}",
            f"- **输出目录**：`{out_dir}`",
        ]
    )
    (out_dir / "report.md").write_text(md, encoding="utf8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return out_dir


if __name__ == "__main__":
    asyncio.run(run_e2e())
