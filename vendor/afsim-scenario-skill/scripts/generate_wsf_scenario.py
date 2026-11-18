#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read a planning project (models.xml + TrackLines/) and generate a WSF
scenario file that mission.exe / scenario_check.exe can consume.

WSF syntax is based ONLY on afsim-skill verified templates:
  - refs/quick-ref.md  最小原型 1/2/3 (air mover, static platform, geometric sensor)
  - refs/complete-ref.md platform/route/sensor blocks
Golden rule: never invent AFSIM syntax.

Usage:
  py generate_wsf_scenario.py --project <规划工程目录> --output <out.txt> [--end-time 7200]
"""

from __future__ import annotations

import argparse
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# ---------------------------------------------------------------- helpers


def dms(value: float, is_lat: bool) -> str:
    """Decimal degrees -> WSF DMS string like 31:12:00n (template-verified)."""
    hemi = ("n" if value >= 0 else "s") if is_lat else ("e" if value >= 0 else "w")
    value = abs(value)
    deg = int(value)
    minutes_full = (value - deg) * 60
    minute = int(minutes_full)
    second = int(round((minutes_full - minute) * 60))
    if second == 60:  # carry
        second = 0
        minute += 1
    if minute == 60:
        minute = 0
        deg += 1
    return f"{deg}:{minute:02d}:{second:02d}{hemi}"


def ms_to_kts(speed_mps: float) -> int:
    return max(1, int(round(speed_mps * 1.94384)))


def first_text(element: ET.Element, tag: str) -> str:
    child = element.find(tag)
    return (child.text or "").strip() if child is not None else ""


def archetype_of(name: str) -> str:
    """air/ship/ground by keywords (same rules as the planning generator)."""
    text = name.lower()
    if any(word in name for word in ("舰", "驱逐", "护卫", "航母")) or any(
        word in text for word in ("ddg", "carrier", "frigate", "ship")
    ):
        return "ship"
    if any(word in name for word in ("预警", "运输", "加油", "轰炸")) or any(
        word in text for word in ("awacs", "bomber")
    ):
        return "air"
    if any(word in name for word in ("防空", "发射", "雷达站", "地面")) or any(
        word in text for word in ("sam", "launcher", "ground")
    ):
        return "ground"
    return "air"


def side_of_color(color: str) -> str:
    """Track line color encodes side: red/blue, green = neutral area track."""
    match = color.replace(" ", "").strip("()")
    parts = [p for p in match.split(",") if p != ""]
    if len(parts) == 3:
        r, g, b = (int(p) for p in parts)
        if g >= 200 and r < 100 and b < 100:
            return "neutral"
        if b >= 150 and r < 100:
            return "blue"
    return "red"


MOVER_BY_ARCHETYPE = {
    "air": "WSF_AIR_MOVER",
    "ship": "WSF_SURFACE_MOVER",
    "ground": "WSF_GROUND_MOVER",
}


def mover_block(archetype: str, indent: str) -> str:
    mover = MOVER_BY_ARCHETYPE[archetype]
    return (
        f"{indent}mover {mover}\n"
        f"{indent}   maximum_radial_acceleration 150 g\n"
        f"{indent}   maximum_linear_acceleration 150 g\n"
        f"{indent}end_mover\n"
    )


SENSOR_BLOCK = (
    "   sensor find WSF_GEOMETRIC_SENSOR\n"
    "      ignore_same_side\n"
    "      frame_time 10 sec\n"
    "      reports_location\n"
    "      on\n"
    "      track_quality 0.5\n"
    "   end_sensor\n"
)

# ---------------------------------------------------------------- parsing


def parse_platforms(models_path: Path) -> list[dict]:
    root = ET.parse(models_path).getroot()
    platforms = []
    for index, target in enumerate(root.findall("./场景信息/动目标")):
        name = first_text(target, "名称") or f"平台_{index + 1}"
        try:
            lon = float(first_text(target, "经度"))
            lat = float(first_text(target, "纬度"))
            alt = float(first_text(target, "高度") or 0)
            speed = float(first_text(target, "速度") or 0)
        except ValueError as exc:
            raise SystemExit(f"platform '{name}' has unparsable position fields: {exc}")
        platforms.append(
            {
                "name": name,
                "lon": lon,
                "lat": lat,
                "alt": alt,
                "speed": speed,
                "track": first_text(target, "轨迹文件地址"),
            }
        )
    return platforms


def parse_track(project: Path, relative: str) -> dict | None:
    path = project / relative
    if not path.is_file():
        return None
    info = ET.parse(path).getroot().find("Info")
    if info is None:
        return None
    line = info.find("line")
    side = side_of_color(line.get("color")) if line is not None else "red"
    waypoints = []
    for point in info.findall("./keyPoints/keyPoint"):
        try:
            waypoints.append(
                {
                    "lat": float(point.get("latitude")),
                    "lon": float(point.get("longitude")),
                    "alt": float(point.get("altitude") or 0),
                }
            )
        except (TypeError, ValueError):
            continue
    return {"side": side, "waypoints": waypoints}


# ---------------------------------------------------------------- emission


def build_wsf(platforms: list, end_time: int) -> str:
    lines: list[str] = [
        "# WSF scenario generated by AFSIM Planner",
        "# Source: planning project models.xml + TrackLines (read back at build time)",
        "# Syntax base: afsim-skill refs/quick-ref.md minimal prototypes 1/2/3",
        "",
    ]

    # one platform_type per (side, archetype), following quick-ref prototype 1
    type_names: dict[tuple[str, str], str] = {}
    for platform in platforms:
        key = (platform["side"], platform["archetype"])
        if key in type_names:
            continue
        side, archetype = key
        type_name = f"{side.upper()}_{archetype.upper()}_TYPE"
        type_names[key] = type_name
        lines.append(f"platform_type {type_name} WSF_PLATFORM")
        lines.append(f"   side {side}")
        lines.append(mover_block(archetype, "   "))
        lines.append(SENSOR_BLOCK)
        lines.append("end_platform_type")
        lines.append("")

    for index, platform in enumerate(platforms):
        side = platform["side"]
        archetype = platform["archetype"]
        type_name = type_names[(side, archetype)]
        instance = f"{side}_{archetype}_{index + 1}"
        lines.append(f"# {platform['name']}")
        lines.append(f"platform {instance} {type_name}")
        lines.append(f"   side {side}")
        if platform["waypoints"]:
            lines.append("   route")
            speed_kts = ms_to_kts(platform["speed"])
            for point in platform["waypoints"]:
                lines.append(
                    f"      position {dms(point['lat'], True)} {dms(point['lon'], False)}"
                    f" altitude {point['alt']:.0f} m msl"
                )
                lines.append(f"         speed {speed_kts} kts")
            lines.append("   end_route")
        else:
            lines.append(
                f"   position {dms(platform['lat'], True)} {dms(platform['lon'], False)}"
                f" altitude {platform['alt']:.0f} m msl"
            )
        lines.append("end_platform")
        lines.append("")

    lines.append("random_seed 1")
    # event_output: verified block from afsim-skill templates/platform/global_config.txt
    # (relative filename lands in mission.exe's cwd = run directory)
    lines.append("event_output")
    lines.append("   file events.evt")
    lines.append("   enable all")
    lines.append("end_event_output")
    lines.append(f"end_time {end_time} sec")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- main


def main() -> None:
    parser = argparse.ArgumentParser(description="Planning project -> WSF scenario")
    parser.add_argument("--project", required=True, help="planning project directory (models.xml + TrackLines/)")
    parser.add_argument("--output", required=True, help="output WSF .txt path")
    parser.add_argument("--end-time", type=int, default=7200, help="simulation end time in seconds (default 7200)")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    models_path = project / "models.xml"
    if not models_path.is_file():
        raise SystemExit(f"models.xml not found in {project}")

    platforms = parse_platforms(models_path)
    if not platforms:
        raise SystemExit("models.xml contains no 动目标 entries")

    for platform in platforms:
        platform["waypoints"] = []
        platform["side"] = "red"
        if platform["track"]:
            track = parse_track(project, platform["track"])
            if track and track["waypoints"]:
                platform["waypoints"] = track["waypoints"]
                if track["side"] in ("red", "blue"):
                    platform["side"] = track["side"]
        platform["archetype"] = archetype_of(platform["name"])

    text = build_wsf(platforms, args.end_time)
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")

    routed = sum(1 for p in platforms if p["waypoints"])
    print(
        f"generated {output} | platforms={len(platforms)} routed={routed} "
        f"end_time={args.end_time}s"
    )


if __name__ == "__main__":
    sys.exit(main())
