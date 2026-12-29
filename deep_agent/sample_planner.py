"""Standalone teaching MCP server for project planning and periodic sampling."""

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import Settings as FastMCPSettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel

# Resolve FastMCP's forward-referenced lifespan annotation after the SDK has loaded.
FastMCPSettings.model_rebuild()
server = FastMCP("afsim-learning-planner", log_level="ERROR", stateless_http=True, json_response=True)


class Schedule(BaseModel):
    intervalSeconds: int


class PlanTask(BaseModel):
    name: str
    goal: str
    phase: str = "执行"
    platform: str = ""
    area: str = ""
    note: str = ""


class StrategyPlan(BaseModel):
    title: str
    strategy: str
    intent: str
    constraints: str
    revisionNotes: str = ""
    tasks: list[PlanTask]
    recommendedRoutes: list[dict] = []


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def plan_sampling(durationSeconds: int, sampleCount: int) -> Schedule:
    """Space periodic samples strictly before the simulation end."""
    if not 1 <= sampleCount <= 60 or not sampleCount < durationSeconds <= 3600:
        raise ValueError("Invalid sample count or duration")
    return Schedule(intervalSeconds=(durationSeconds - 1) // sampleCount)


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def plan_project(
    sceneMetadata: dict,
    objective: str,
    previousAnalysis: dict | None = None,
) -> StrategyPlan:
    """Generate a structured mission strategy plan from authoritative scene metadata and optional prior feedback."""
    if len(objective.strip()) > 2000 or len(str(sceneMetadata).encode("utf8")) > 65536:
        raise ValueError("Scene metadata or objective exceeds the size limit")
    platforms = sceneMetadata.get("platforms", [])
    areas = sceneMetadata.get("areas", [])
    count = len(platforms) + len(areas)
    prior_reason = (previousAnalysis or {}).get("failureReason") or ""
    prior_advice = (previousAnalysis or {}).get("advice") or ""
    round_num = int((previousAnalysis or {}).get("round", 0)) + 1
    revision_notes = (
        f"第 {round_num} 轮修订：针对上轮问题（{prior_reason}），参考建议（{prior_advice}）调整航线与交战时机。"
        if prior_reason or prior_advice
        else ""
    )
    red_platforms = [p for p in platforms if p.get("side") == "red"]
    blue_platforms = [p for p in platforms if p.get("side") == "blue"]
    tasks = []
    routes = []
    for p in blue_platforms:
        name = p.get("name", "蓝方平台")
        target = red_platforms[0] if red_platforms else (areas[0] if areas else None)
        target_name = target.get("name", "") if isinstance(target, dict) else ""
        tasks.append(
            PlanTask(
                name=f"{name} 机动与任务执行",
                goal=f"按规划航线推进并对 {target_name or '目标区'} 实施侦察/打击",
                phase="突防" if p.get("weapons") else "警戒",
                platform=name,
                area=target_name,
                note=prior_advice[:160] if prior_advice else "保持编队协同与传感器覆盖",
            )
        )
        if not p.get("stationary") and isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lon"), (int, float)):
            lat, lon = float(p["lat"]), float(p["lon"])
            alt = float(p.get("alt_m", 8000))
            offset = 0.08 * round_num if round_num > 1 else 0.0
            dest_lat = float(target["lat"]) if isinstance(target, dict) and "lat" in target else (
                float(target["center"]["lat"]) if isinstance(target, dict) and isinstance(target.get("center"), dict) else lat + 0.3
            )
            dest_lon = float(target["lon"]) if isinstance(target, dict) and "lon" in target else (
                float(target["center"]["lon"]) if isinstance(target, dict) and isinstance(target.get("center"), dict) else lon + 0.3
            )
            routes.append(
                {
                    "platform": name,
                    "targetName": target_name,
                    "route": [
                        {"lat": round(lat, 5), "lon": round(lon, 5), "altM": alt, "type": "IP", "label": name},
                        {
                            "lat": round((lat + dest_lat) / 2 + offset, 5),
                            "lon": round((lon + dest_lon) / 2, 5),
                            "altM": alt,
                            "type": "TurnPoint",
                            "label": f"机动转弯点 R{round_num}",
                        },
                        {
                            "lat": round(dest_lat, 5),
                            "lon": round(dest_lon, 5),
                            "altM": alt,
                            "type": "TARGET",
                            "label": target_name or "目标点",
                        },
                    ],
                }
            )
    if not tasks:
        tasks = [
            PlanTask(name="核对场景元数据", goal="检查平台、坐标、轨迹和区域是否完整", phase="准备"),
            PlanTask(name="制定仿真验证方案", goal=objective.strip() or "完成态势建模与仿真验证", phase="执行"),
        ]
    strategy_name = (
        f"第 {round_num} 轮策略：{objective.strip()[:48]}"
        if objective.strip()
        else f"第 {round_num} 轮综合行动方案"
    )
    return StrategyPlan(
        title=sceneMetadata.get("title", "AFSIM 策略规划")[:200],
        strategy=strategy_name,
        intent=objective.strip() or "根据保存的场景元数据制定并验证任务策略",
        constraints=f"以 sceneRef={sceneMetadata.get('sceneRef', '未指定')} 的权威元数据为准。共 {count} 个场景元素。",
        revisionNotes=revision_notes,
        tasks=tasks,
        recommendedRoutes=routes,
    )


if __name__ == "__main__":
    server.run(transport="stdio")
