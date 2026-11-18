#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a scenario project from the 测试223 template.

Only models.xml and TrackLines/*.xml are rewritten. Every other file and
directory is copied byte-for-byte from the template.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import shutil
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "测试223"
DEFAULT_CENTER = (31.2, 122.4)
NS = uuid.NAMESPACE_URL
INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def fail(message: str, detail: str | None = None) -> None:
    print(json.dumps({"ok": False, "error": message, "detail": detail}, ensure_ascii=False), flush=True)
    raise SystemExit(1)


def parse_position(raw: str) -> dict | None:
    text = str(raw or "")
    lat = lon = None
    dms = re.search(
        r"(\d{1,3}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)\s*([NS])\s*[,，\s]+\s*(\d{1,3}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)\s*([EW])",
        text,
        re.I,
    )
    if dms:
        lat = float(dms.group(1)) + float(dms.group(2)) / 60 + float(dms.group(3)) / 3600
        lon = float(dms.group(5)) + float(dms.group(6)) / 60 + float(dms.group(7)) / 3600
        if dms.group(4).upper() == "S":
            lat = -lat
        if dms.group(8).upper() == "W":
            lon = -lon
    else:
        decimal = re.search(
            r"(-?\d{1,3}(?:\.\d+)?)\s*°?\s*([NS])?\s*[,，\s]+\s*(-?\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])?",
            text,
            re.I,
        )
        if decimal:
            lat = float(decimal.group(1))
            lon = float(decimal.group(3))
            if decimal.group(2) and decimal.group(2).upper() == "S":
                lat = -abs(lat)
            if decimal.group(4) and decimal.group(4).upper() == "W":
                lon = -abs(lon)
    if lat is None or lon is None:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None

    alt = re.search(r"/\s*(\d+(?:\.\d+)?)\s*m", text, re.I)
    if not alt:
        alt = re.search(r"altitude\s*(\d+(?:\.\d+)?)\s*m", text, re.I)
    alt_m = float(alt.group(1)) if alt else None
    return {"lat": lat, "lon": lon, "alt_m": alt_m}


def offset(center: dict, east_km: float, north_km: float) -> tuple[float, float]:
    lat = center["lat"] + north_km / 111.32
    lon = center["lon"] + east_km / (111.32 * max(0.2, math.cos(math.radians(center["lat"]))))
    return max(-89.9, min(89.9, lat)), lon


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def safe_filename(value: str, fallback: str) -> str:
    cleaned = INVALID_FILENAME.sub("_", str(value or "")).strip().strip(".")
    return cleaned[:80] or fallback


def archetype_of(row: dict) -> str:
    text = " ".join(str(row.get(key, "")) for key in ("name", "type", "weapons"))
    if re.search(r"舰|ship|ddg|驱逐|护卫|航母|carrier|frigate", text, re.I):
        return "ship"
    if re.search(r"预警|awacs|e-2|运输|加油|轰炸|bomber", text, re.I):
        return "awacs"
    if re.search(r"防空|sam|发射|launcher|雷达站|地面|ground", text, re.I):
        return "ground"
    return "air"


def side_of(row: dict) -> str:
    value = str(row.get("side", ""))
    if "蓝" in value:
        return "blue"
    if "中立" in value:
        return "white"
    return "red"


def pick_area(areas: list[dict], row: dict, index: int) -> dict | None:
    if not areas:
        return None
    side = side_of(row)
    if side == "blue":
        keywords = ("交战", "拦截", "侦察")
    elif side == "red":
        keywords = ("巡逻", "待机", "侦察")
    else:
        keywords = ()
    preferred = [
        area for area in areas if any(word in str(area.get("kind", "")) for word in keywords)
    ]
    rest = [area for area in areas if area not in preferred]
    ordered = preferred + rest
    return ordered[index % len(ordered)] if ordered else None


def parse_radius_km(size: str) -> float | None:
    match = re.search(r"半径\s*(\d+(?:\.\d+)?)\s*(km|公里|m|米)", str(size or ""), re.I)
    if not match:
        return None
    value = float(match.group(1))
    return value / 1000 if match.group(2).lower() in ("m", "米") else value


def parse_box_km(size: str) -> tuple[float, float] | None:
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*[×xX*]\s*(\d+(?:\.\d+)?)\s*(km|公里|m|米)?",
        str(size or ""),
        re.I,
    )
    if not match:
        return None
    scale = 0.001 if match.group(3) and match.group(3).lower() in ("m", "米") else 1
    return float(match.group(1)) * scale, float(match.group(2)) * scale


def area_points(area: dict) -> tuple[list[tuple[float, float]], str | None]:
    center = parse_position(str(area.get("position", "")))
    if not center:
        return [], "区域缺少可解析的中心点"
    shape = str(area.get("shape", "圆形"))
    radius = parse_radius_km(str(area.get("size", "")))
    box = parse_box_km(str(area.get("size", "")))
    warning = None

    if "矩形" in shape or "方形" in shape:
        width, height = box if box else (80.0, 40.0)
        points = [
            offset(center, -width / 2, -height / 2),
            offset(center, width / 2, -height / 2),
            offset(center, width / 2, height / 2),
            offset(center, -width / 2, height / 2),
        ]
        return points + [points[0]], warning

    if "多边形" in shape:
        width, height = box if box else (80.0, 40.0)
        warning = "多边形区域当前按外接矩形近似"
        points = [
            offset(center, -width / 2, -height / 2),
            offset(center, width / 2, -height / 2),
            offset(center, width / 2, height / 2),
            offset(center, -width / 2, height / 2),
        ]
        return points + [points[0]], warning

    radius_km = radius or 50.0
    points = []
    for index in range(16):
        angle = (index / 16.0) * math.tau
        points.append(offset(center, math.cos(angle) * radius_km, math.sin(angle) * radius_km))
    return points + [points[0]], warning


def first_text(element: ET.Element, tag: str) -> str:
    child = element.find(tag)
    return (child.text or "") if child is not None else ""


def set_text(element: ET.Element, tag: str, value: str) -> None:
    child = element.find(tag)
    if child is None:
        child = ET.SubElement(element, tag)
    child.text = str(value)


def choose_model_template(templates: list[ET.Element], archetype: str) -> tuple[ET.Element, str | None]:
    by_name = {first_text(item, "名称"): item for item in templates}
    if archetype == "awacs" and "E-2C" in by_name:
        return by_name["E-2C"], None
    if "F-18" in by_name:
        if archetype in ("ship", "ground"):
            return by_name["F-18"], f"{archetype} 平台暂无专用模型模板，暂用 F-18 模型，请按需替换"
        return by_name["F-18"], None
    return templates[0], None


def make_target(
    template: ET.Element,
    row: dict,
    index: int,
    session_id: str,
    track_path: str,
) -> tuple[ET.Element, str | None, dict]:
    target = copy.deepcopy(template)
    archetype = archetype_of(row)
    name = str(row.get("name") or row.get("type") or f"平台_{index + 1}")
    position = parse_position(str(row.get("position", "")))
    warning = None
    if not position:
        position = {
            "lat": DEFAULT_CENTER[0] + index * 0.05,
            "lon": DEFAULT_CENTER[1] + index * 0.05,
            "alt_m": None,
        }
        warning = f"平台「{name}」位置无法解析，使用默认坐标"
    altitude = position["alt_m"]
    if altitude is None:
        altitude = 0.0 if archetype in ("ship", "ground") else 8000.0

    weapons = str(row.get("weapons", ""))
    weapon_type = re.split(r"[/,，;；]", weapons)[0].strip() if weapons else ""
    weapon_type = re.sub(r"[×xX*]\s*\d+.*$", "", weapon_type).strip()
    quantities = [int(value) for value in re.findall(r"[×xX*]\s*(\d+)", weapons)]
    weapon_count = sum(quantities) if quantities else 0
    sensors = str(row.get("sensors", ""))
    eo = 1 if re.search(r"光电|EO|IR|红外|SAR", sensors, re.I) else 0
    unmanned = "无人" if re.search(r"无人|UAV|无人机|drone", name, re.I) else "有人"
    speed = 15.0 if archetype == "ship" else 0.0 if archetype == "ground" else 60.0

    set_text(target, "名称", name)
    set_text(target, "ID", str(uuid.uuid5(NS, f"{session_id}|{name}|{index}")))
    set_text(target, "经度", f"{position['lon']:.7f}")
    set_text(target, "纬度", f"{position['lat']:.7f}")
    set_text(target, "高度", f"{altitude:.4f}")
    set_text(target, "速度", f"{speed:.4f}")
    set_text(target, "武器类型", weapon_type)
    set_text(target, "武器数量", f"{weapon_count:.4f}")
    set_text(target, "光电载荷", f"{float(eo):.4f}")
    set_text(target, "有人无人", unmanned)
    set_text(target, "轨迹文件地址", track_path)
    set_text(target, "实体类型", "4")
    set_text(target, "偏航角", "0.0000")
    set_text(target, "俯仰角", "0.0000")
    set_text(target, "滚转角", "0.0000")
    spec = {
        "name": name,
        "side": side_of(row),
        "type": str(row.get("type", "")),
        "archetype": archetype,
        "lat": round(position["lat"], 5),
        "lon": round(position["lon"], 5),
        "alt_m": round(altitude, 2),
        "speed": speed,
        "sensors": sensors,
        "weapons": weapons,
    }
    return target, warning, spec


def apply_line_color(info: ET.Element, side: str) -> None:
    color = "(255,0,0)" if side == "red" else "(0,0,255)" if side == "blue" else "(0,255,0)"
    for tag in ("line", "heightLine", "featureLine"):
        node = info.find(tag)
        if node is not None:
            node.set("color", color)


def make_track(
    template_info: ET.Element,
    name: str,
    track_id: str,
    points: list[dict],
    side: str,
) -> ET.Element:
    root = ET.Element("TrackLine")
    info = copy.deepcopy(template_info)
    root.append(info)
    info.set("id", f"route_{track_id}")
    name_node = info.find("name")
    if name_node is None:
        name_node = ET.SubElement(info, "name")
    name_node.text = name
    type_node = info.find("type")
    if type_node is None:
        type_node = ET.SubElement(info, "type")
    type_node.text = "0"
    group_node = info.find("groupName")
    if group_node is None:
        group_node = ET.SubElement(info, "groupName")
    group_node.text = ""
    apply_line_color(info, side)

    key_points = info.find("keyPoints")
    if key_points is None:
        key_points = ET.SubElement(info, "keyPoints")
    for child in list(key_points):
        key_points.remove(child)

    for index, point in enumerate(points):
        attrs = {
            "latitude": f"{point['lat']:.7f}",
            "time": "0",
            "index": str(index),
            "type": point.get("type", "TurnPoint"),
            "roll": "0",
            "text": point.get("text", ""),
            "longitude": f"{point['lon']:.7f}",
            "pitch": "0",
            "height": "0.0000000",
            "altitude": f"{float(point.get('alt', 0.0)):.7f}",
            "yaw": f"{float(point.get('yaw', 0.0)):.3f}",
        }
        ET.SubElement(key_points, "keyPoint", attrs)
    return root


def track_for_platform(
    row: dict,
    index: int,
    area: dict | None,
    session_id: str,
    template_info: ET.Element,
    track_name: str,
) -> tuple[ET.Element, list[str], list[dict]]:
    warnings: list[str] = []
    name = str(row.get("name") or row.get("type") or f"平台_{index + 1}")
    start = parse_position(str(row.get("position", "")))
    if not start:
        start = {
            "lat": DEFAULT_CENTER[0] + index * 0.05,
            "lon": DEFAULT_CENTER[1] + index * 0.05,
            "alt_m": None,
        }
        warnings.append(f"平台「{name}」位置无法解析，使用默认坐标")
    alt = start["alt_m"]
    if alt is None:
        alt = 0.0 if archetype_of(row) in ("ship", "ground") else 8000.0

    target = parse_position(str(area.get("position", ""))) if area else None
    if target:
        mid_lat = (start["lat"] + target["lat"]) / 2
        mid_lon = (start["lon"] + target["lon"]) / 2
        points = [
            {"lat": start["lat"], "lon": start["lon"], "alt": alt, "type": "IP", "text": name},
            {"lat": mid_lat, "lon": mid_lon, "alt": alt, "type": "TurnPoint", "text": ""},
            {
                "lat": target["lat"],
                "lon": target["lon"],
                "alt": 0.0,
                "type": "TARGET",
                "text": str(area.get("name", "目标区")),
            },
        ]
    else:
        end_lat, end_lon = offset(start, 20.0, 8.0)
        points = [
            {"lat": start["lat"], "lon": start["lon"], "alt": alt, "type": "IP", "text": name},
            {"lat": end_lat, "lon": end_lon, "alt": 0.0, "type": "TARGET", "text": "目标点"},
        ]

    for point_index, point in enumerate(points):
        next_point = points[point_index + 1] if point_index + 1 < len(points) else point
        point["yaw"] = bearing(point["lat"], point["lon"], next_point["lat"], next_point["lon"])

    info = make_track(
        template_info=template_info,
        name=track_name,
        track_id=str(uuid.uuid5(NS, f"{session_id}|track|{name}|{index}")),
        points=points,
        side=side_of(row),
    )
    waypoints = [
        {
            "lat": round(point["lat"], 5),
            "lon": round(point["lon"], 5),
            "alt_m": round(float(point.get("alt", 0.0)), 2),
            "type": point.get("type", "TurnPoint"),
            "text": point.get("text", ""),
        }
        for point in points
    ]
    return info, warnings, waypoints


def build_area_track(
    area: dict,
    index: int,
    session_id: str,
    template_info: ET.Element,
    track_name: str,
) -> tuple[ET.Element | None, str | None, list[dict]]:
    points, warning = area_points(area)
    if not points:
        return None, f"区域「{area.get('name') or index + 1}」{warning or '无法生成几何'}", []
    key_points = []
    for point_index, (lat, lon) in enumerate(points):
        next_index = min(point_index + 1, len(points) - 1)
        next_lat, next_lon = points[next_index]
        key_points.append(
            {
                "lat": lat,
                "lon": lon,
                "alt": 0.0,
                "type": "TurnPoint",
                "text": str(area.get("name", "")) if point_index == 0 else "",
                "yaw": bearing(lat, lon, next_lat, next_lon),
            }
        )
    info = make_track(
        template_info=template_info,
        name=track_name,
        track_id=str(uuid.uuid5(NS, f"{session_id}|area|{index}")),
        points=key_points,
        side="green",
    )
    polygon = [{"lat": round(lat, 5), "lon": round(lon, 5)} for lat, lon in points]
    return info, warning, polygon


def file_hashes(root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if relative == "models.xml" or relative.startswith("TrackLines/"):
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        hashes[relative] = digest
    return hashes


def write_xml(tree: ET.ElementTree, path: Path, spaced_declaration: bool) -> None:
    root = tree.getroot()
    try:
        ET.indent(root, space="    ")
    except AttributeError:
        pass
    body = ET.tostring(root, encoding="unicode")
    declaration = '<?xml version="1.0" encoding="UTF-8" ?>' if spaced_declaration else '<?xml version="1.0" encoding="UTF-8"?>'
    path.write_text(f"{declaration}\n{body}\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a scenario project from the 测试223 template")
    parser.add_argument("--input", required=True, help="input JSON path")
    parser.add_argument("--output", required=True, help="output project directory")
    parser.add_argument("--template", default=str(DEFAULT_TEMPLATE), help="template project directory")
    parser.add_argument("--force", action="store_true", help="replace an existing output directory")
    parser.add_argument(
        "--keep-existing-tracks",
        action="store_true",
        help="keep template TrackLines/*.xml instead of replacing them",
    )
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    template = Path(args.template).resolve()
    output = Path(args.output).resolve()
    try:
        data = json.loads(input_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        fail("输入 JSON 读取失败", str(exc))

    if not template.is_dir():
        fail("模板目录不存在", str(template))
    if not (template / "models.xml").is_file():
        fail("模板缺少 models.xml", str(template))
    if output.exists():
        if not args.force:
            fail("输出目录已存在（使用 --force 覆盖）", str(output))
        shutil.rmtree(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(template, output)
    preserved_before = file_hashes(output)

    session_id = str(data.get("sessionId") or "session")
    deployment = data.get("deployment") or []
    areas = data.get("areas") or []
    if not isinstance(deployment, list):
        fail("deployment 必须是数组")
    if not isinstance(areas, list):
        fail("areas 必须是数组")

    models_path = output / "models.xml"
    try:
        model_tree = ET.parse(models_path)
    except Exception as exc:
        fail("models.xml 解析失败", str(exc))
    model_root = model_tree.getroot()
    scene = model_root.find("场景信息")
    if scene is None:
        scene = ET.SubElement(model_root, "场景信息")
    templates = [copy.deepcopy(item) for item in scene.findall("动目标")]
    if not templates:
        fail("模板 models.xml 中没有动目标模板")
    for child in list(scene):
        if child.tag == "动目标":
            scene.remove(child)

    tracks_dir = output / "TrackLines"
    tracks_dir.mkdir(parents=True, exist_ok=True)
    if not args.keep_existing_tracks:
        for old in tracks_dir.glob("*.xml"):
            old.unlink()

    template_track_path = template / "TrackLines" / "绥中测试.xml"
    if template_track_path.is_file():
        track_tree = ET.parse(template_track_path)
        track_info = track_tree.getroot().find("Info")
    else:
        track_info = None
    if track_info is None:
        fail("模板缺少 TrackLines/绥中测试.xml 的 Info 节点", str(template_track_path))

    warnings: list[str] = []
    used_track_names: set[str] = set()
    tracks: list[dict] = []
    scene_platforms: list[dict] = []

    for index, row in enumerate(deployment):
        archetype = archetype_of(row)
        model_template, model_warning = choose_model_template(templates, archetype)
        if model_warning:
            warnings.append(model_warning)
        name = str(row.get("name") or row.get("type") or f"平台_{index + 1}")
        base = f"航线_{safe_filename(name, f'平台_{index + 1}')}"
        track_name = base
        suffix = 2
        while track_name in used_track_names:
            track_name = f"{base}_{suffix}"
            suffix += 1
        used_track_names.add(track_name)

        target_area = pick_area(areas, row, index)
        track_info_element, track_warnings, waypoints = track_for_platform(
            row=row,
            index=index,
            area=target_area,
            session_id=session_id,
            template_info=track_info,
            track_name=track_name,
        )
        warnings.extend(track_warnings)
        target, target_warning, platform_spec = make_target(
            template=model_template,
            row=row,
            index=index,
            session_id=session_id,
            track_path=f"TrackLines/{track_name}.xml",
        )
        if target_warning:
            warnings.append(target_warning)
        scene.append(target)
        platform_spec["track"] = waypoints
        scene_platforms.append(platform_spec)

        track_path = tracks_dir / f"{track_name}.xml"
        write_xml(ET.ElementTree(track_info_element), track_path, spaced_declaration=False)
        tracks.append({"name": track_name, "path": f"TrackLines/{track_name}.xml", "kind": "platform"})

    area_tracks = 0
    scene_areas: list[dict] = []
    for index, area in enumerate(areas):
        base = f"区域_{safe_filename(str(area.get('name') or f'区域_{index + 1}'), f'区域_{index + 1}')}"
        track_name = base
        suffix = 2
        while track_name in used_track_names:
            track_name = f"{base}_{suffix}"
            suffix += 1
        used_track_names.add(track_name)
        info, warning, polygon = build_area_track(
            area=area,
            index=index,
            session_id=session_id,
            template_info=track_info,
            track_name=track_name,
        )
        if warning:
            warnings.append(warning)
        if info is None:
            continue
        center = parse_position(str(area.get("position", "")))
        scene_areas.append(
            {
                "name": str(area.get("name") or f"区域_{index + 1}"),
                "kind": str(area.get("kind", "")),
                "shape": str(area.get("shape", "圆形")),
                "size": str(area.get("size", "")),
                "center": {
                    "lat": round(center["lat"], 5) if center else None,
                    "lon": round(center["lon"], 5) if center else None,
                },
                "polygon": polygon,
            }
        )
        track_path = tracks_dir / f"{track_name}.xml"
        write_xml(ET.ElementTree(info), track_path, spaced_declaration=False)
        tracks.append({"name": track_name, "path": f"TrackLines/{track_name}.xml", "kind": "area"})
        area_tracks += 1

    for target in scene.findall("动目标"):
        track_ref = first_text(target, "轨迹文件地址")
        if track_ref and not (output / track_ref).is_file():
            warnings.append(f"动目标「{first_text(target, '名称')}」引用的轨迹文件不存在：{track_ref}")

    write_xml(model_tree, models_path, spaced_declaration=True)

    # Re-parse both rewritten XML files to prove they are well formed.
    try:
        ET.parse(models_path)
        for track in tracks:
            ET.parse(output / track["path"])
    except Exception as exc:
        fail("生成的 XML 未通过解析校验", str(exc))

    issues: list[str] = []
    target_nodes = scene.findall("动目标")
    for index, target in enumerate(target_nodes):
        for tag in ("名称", "ID", "经度", "纬度", "轨迹文件地址"):
            if not first_text(target, tag).strip():
                issues.append(f"第 {index + 1} 个动目标缺少 {tag}")
        track_ref = first_text(target, "轨迹文件地址")
        if track_ref and not (output / track_ref).is_file():
            issues.append(f"动目标「{first_text(target, '名称')}」引用的轨迹文件不存在")
    for track in tracks:
        try:
            root = ET.parse(output / track["path"]).getroot()
        except Exception as exc:
            issues.append(f"{track['path']} 解析失败：{exc}")
            continue
        if root.tag != "TrackLine":
            issues.append(f"{track['path']} 根节点不是 TrackLine")
            continue
        info = root.find("Info")
        if info is None:
            issues.append(f"{track['path']} 缺少 Info")
            continue
        points = info.findall("./keyPoints/keyPoint")
        if len(points) < 2:
            issues.append(f"{track['path']} 少于 2 个 keyPoint")
        for point_index, point in enumerate(points):
            for attr in ("latitude", "longitude", "height", "altitude"):
                if point.get(attr) is None:
                    issues.append(f"{track['path']} 第 {point_index + 1} 个点缺少 {attr}")
            if point.get("index") != str(point_index):
                issues.append(f"{track['path']} 第 {point_index + 1} 个点 index 不连续")
    if issues:
        fail("场景工程校验未通过", "；".join(issues[:12]))

    preserved_after = file_hashes(output)
    if preserved_after != preserved_before:
        changed = sorted(set(preserved_before) ^ set(preserved_after)) or [
            key for key in preserved_before if preserved_before[key] != preserved_after.get(key)
        ]
        fail("模板中非目标文件被意外修改", "、".join(changed[:10]))

    files = sorted(
        str(path.relative_to(output)).replace("\\", "/")
        for path in output.rglob("*")
        if path.is_file()
    )
    result = {
        "ok": True,
        "output": str(output),
        "template": str(template),
        "models": len(target_nodes),
        "tracks": len(tracks),
        "platformTracks": len(tracks) - area_tracks,
        "areaTracks": area_tracks,
        "platforms": len(deployment),
        "areas": len(areas),
        "warnings": warnings,
        "files": files,
        "preservedFiles": len(preserved_after),
        "scene": {
            "title": str(data.get("title", "")),
            "platforms": scene_platforms,
            "areas": scene_areas,
        },
        "checks": {
            "xmlParsed": True,
            "referencesValid": True,
            "templateFilesPreserved": True,
        },
    }
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        import traceback

        traceback.print_exc(file=sys.stderr)
        fail("场景工程生成失败", str(exc))
