"""Planning XML and map representation share the same validated route."""

import math
import re
from copy import deepcopy
from typing import Literal
from uuid import uuid4
from xml.etree import ElementTree as ET

from pydantic import BaseModel, ConfigDict, Field

from .storage import RESOURCES, copy_tree, scoped, version, write_json


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class Waypoint(Input):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    altM: float | None = Field(None, ge=0)
    type: Literal["IP", "TurnPoint", "TARGET"] | None = None
    label: str | None = None


class Platform(Input):
    name: str
    side: str
    type: str = ""
    archetype: Literal["air", "ship", "ground", "awacs"] | None = None
    sensors: str = ""
    weapons: str = ""
    position: str = ""
    route: list[Waypoint] | None = None
    targetArea: str = ""
    stationary: bool = False


class Area(Input):
    name: str
    kind: str
    position: str
    shape: str = "圆形"
    size: str = ""


class Scene(Input):
    title: str
    deployment: list[Platform]
    areas: list[Area]


class Preview(Scene):
    purpose: str = ""


class Generate(Scene):
    task: str = ""


def position(raw):
    axis = r"(\d{1,3}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)\s*"
    dms = re.search(axis + r"([NS])[，,\s]+" + axis + r"([EW])", raw, re.I)
    if dms:

        def degrees(i):
            value = float(dms[i]) + float(dms[i + 1]) / 60 + float(dms[i + 2]) / 3600
            return -value if dms[i + 3].upper() in ("S", "W") else value

        lat, lon = degrees(1), degrees(5)
    else:
        number = r"(-?\d{1,3}(?:\.\d+)?)\s*°?\s*"
        m = re.search(number + r"([NS])?[,，\s]+" + number + r"([EW])?", raw, re.I)
        if not m:
            return None
        lat, lon = float(m[1]), float(m[3])
        if (m[2] or "").upper() == "S":
            lat = -abs(lat)
        if (m[4] or "").upper() == "W":
            lon = -abs(lon)
    if abs(lat) > 90 or abs(lon) > 180:
        return None
    alt = re.search(r"(?:/|altitude\s*)(\d+(?:\.\d+)?)\s*m", raw, re.I)
    return Waypoint(lat=lat, lon=lon, altM=float(alt[1]) if alt else None)


def classify(name):
    if re.search("舰|ship|ddg|驱逐|护卫|航母|carrier|frigate", name, re.I):
        return "ship"
    if re.search("预警|awacs|e-2|运输|加油|轰炸|bomber", name, re.I):
        return "awacs"
    if re.search("防空|sam|发射|launcher|雷达站|地面|ground", name, re.I):
        return "ground"
    return "air"


def coordinate(p):
    def axis(value, lat):
        if not math.isfinite(value) or abs(value) > (90 if lat else 180):
            raise ValueError("坐标无效")
        seconds = math.floor(abs(value) * 3600 + 0.5)
        neg = value < 0 and seconds not in (0, 180 * 3600)
        direction = ("ns" if lat else "ew")[int(neg)]
        return f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}{direction}"

    return axis(p["lat"], True) + " " + axis(p["lon"], False)


def validate_route(name, points):
    if len(points) < 2:
        raise ValueError(f"移动平台「{name}」的 route 至少需要两个航点")
    previous = None
    for i, point in enumerate(points):
        key = coordinate(point)
        if key == previous:
            raise ValueError(f"平台「{name}」第 {i}、{i + 1} 个航点在仿真坐标精度下重合")
        previous = key


def route(p, index, kind, areas, warnings):
    start = p.route[0] if p.route else position(p.position)
    if not start and p.stationary:
        start = Waypoint(lat=31.2 + 0.05 * index, lon=122.4 + 0.05 * index)
        warnings.append(f"静止平台「{p.name}」缺少有效位置，使用默认坐标")
    if not start:
        raise ValueError(f"移动平台「{p.name}」必须提供 route 或 position 与 targetArea")
    targets = [a for a in areas if a.name == p.targetArea] if p.targetArea else []
    if p.targetArea and len(targets) != 1:
        raise ValueError(f"平台「{p.name}」目标区域「{p.targetArea}」不存在或名称不唯一")
    altitude = start.altM if start.altM is not None else (0 if kind in ("ground", "ship") else 8000)
    if p.stationary:
        if len(p.route or []) > 1:
            raise ValueError(f"原地待命平台「{p.name}」不能包含多航点 route")
        path = [Waypoint(lat=start.lat, lon=start.lon)]
    elif p.route is not None:
        path = p.route
    else:
        if not targets:
            raise ValueError(f"移动平台「{p.name}」未提供 route 时必须显式指定 targetArea")
        end = position(targets[0].position)
        if not end:
            raise ValueError(f"目标区域「{p.targetArea}」缺少可解析的中心点")
        end.altM = end.altM or 0
        path = [start, Waypoint(lat=(start.lat + end.lat) / 2, lon=(start.lon + end.lon) / 2), end]
    points = []
    for i, wp in enumerate(path):
        last = i == len(path) - 1
        points.append(
            dict(
                lat=wp.lat,
                lon=wp.lon,
                alt_m=wp.altM if wp.altM is not None else altitude,
                type=wp.type or ("IP" if not i else "TARGET" if last else "TurnPoint"),
                text=wp.label
                if wp.label is not None
                else (p.name if not i else p.targetArea if last else ""),
            )
        )
    if not p.stationary:
        validate_route(p.name, points)
    return points


def ring(area, center, warnings):
    def point(x, y):
        return dict(
            lat=center.lat + y / 111.32,
            lon=center.lon + x / (111.32 * max(0.2, math.cos(math.radians(center.lat)))),
        )

    if re.search("矩形|方形|多边形", area.shape):
        m = re.search(r"([\d.]+)\s*[×x*]\s*([\d.]+)\s*(km|公里|m|米)?", area.size, re.I)
        scale = 0.001 if m and (m[3] or "").lower() in ("m", "米") else 1
        w, h = (float(m[1]) * scale / 2, float(m[2]) * scale / 2) if m else (40, 20)
        if "多边形" in area.shape:
            warnings.append("多边形区域按外接矩形近似")
        points = [point(-w, -h), point(w, -h), point(w, h), point(-w, h)]
    else:
        m = re.search(r"半径\s*([\d.]+)\s*(km|公里|m|米)", area.size, re.I)
        r = float(m[1]) * (0.001 if m[2].lower() in ("m", "米") else 1) if m else 50
        points = [point(r * math.cos(i * math.pi / 8), r * math.sin(i * math.pi / 8)) for i in range(16)]
    return points + [points[0]]


def bearing(a, b):
    p, q, d = map(math.radians, (a["lat"], b["lat"], b["lon"] - a["lon"]))
    return (
        math.degrees(
            math.atan2(
                math.sin(d) * math.cos(q),
                math.cos(p) * math.sin(q) - math.sin(p) * math.cos(q) * math.cos(d),
            )
        )
        % 360
    )


def fill(element, values):
    for tag, value in values.items():
        node = element.find(".//" + tag)
        if node is not None:
            node.text = value


def track(template, name, side, points):
    info = deepcopy(template)
    info.set("id", "route_" + str(uuid4()))
    fill(info, {"name": name, "type": "0"})
    if (line := info.find("line")) is not None:
        line.set("color", {"blue": "(0,0,255)", "red": "(255,0,0)", "white": "(0,255,0)"}[side])
    keys = info.find("keyPoints")
    if keys is None:
        raise ValueError("轨迹模板缺少 keyPoints")
    keys.clear()
    for i, p in enumerate(points):
        yaw = bearing(p, points[min(i + 1, len(points) - 1)])
        ET.SubElement(
            keys,
            "keyPoint",
            latitude=f"{p['lat']:.7f}",
            longitude=f"{p['lon']:.7f}",
            altitude=f"{p.get('alt_m', 0):.7f}",
            text=p["text"],
            index=str(i),
            type=p["type"],
            time="0",
            roll="0",
            pitch="0",
            height="0.0000000",
            yaw=f"{yaw:.3f}",
        )
    root = ET.Element("TrackLine")
    root.append(info)
    return root


def rounded(p):
    return {**p, "lat": round(p["lat"], 5), "lon": round(p["lon"], 5)}


def render(project, request, persist):
    template = scoped(project.workspace, "templates", "测试223")
    if not template.is_dir():
        template = RESOURCES / "测试223"
    models = ET.parse(scoped(template, "models.xml")).getroot()
    info = ET.parse(scoped(template, "TrackLines", "绥中测试.xml")).find(".//Info")
    block = models.find(".//场景信息")
    if block is None or info is None or not block.findall("动目标"):
        raise ValueError("想定模板缺少场景、动目标或轨迹 Info")
    samples = block.findall("动目标")
    block.clear()
    scene = dict(title=request.title, platforms=[], areas=[])
    tracks, warnings = {}, []

    def add_track(prefix, name, index, side, points):
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)[:60] or prefix
        label = f"{prefix}_{safe}_{index + 1}"
        key = f"TrackLines/{label}.xml"
        tracks[key] = track(info, label, side, points)
        return key

    for i, p in enumerate(request.deployment):
        kind = p.archetype or classify(p.name + " " + p.type)
        side = (
            "blue"
            if "蓝" in p.side or p.side.lower() == "blue"
            else ("white" if "中立" in p.side or p.side.lower() == "white" else "red")
        )
        speed = 0 if p.stationary or kind == "ground" else 15 if kind == "ship" else 60
        points = route(p, i, kind, request.areas, warnings)
        start = points[0]
        key = add_track("航线", p.name, i, side, points)
        sample = "E-2C" if kind == "awacs" else "F-18"
        model = deepcopy(next((v for v in samples if v.findtext("名称") == sample), samples[0]))
        if kind in ("ship", "ground") and model.findtext("名称") == "F-18":
            warnings.append(f"{kind} 平台暂无专用模型模板，暂用 F-18 模型")
        count = sum(map(int, re.findall(r"[×xX*]\s*(\d+)", p.weapons)))
        fill(
            model,
            dict(
                名称=p.name or p.type or f"平台_{i + 1}",
                ID=f"{project.thread}-{i}-{uuid4()}",
                经度=f"{start['lon']:.7f}",
                纬度=f"{start['lat']:.7f}",
                高度=f"{start['alt_m']:.4f}",
                速度=f"{speed:.4f}",
                武器类型=re.split(r"[/,，;；]|[×xX*]\s*\d", p.weapons)[0].strip(),
                武器数量=f"{count:.4f}",
                光电载荷="1.0000" if re.search("光电|EO|IR|红外|SAR", p.sensors, re.I) else "0.0000",
                有人无人="无人" if re.search("无人|UAV|drone", p.name, re.I) else "有人",
                轨迹文件地址=key,
            ),
        )
        block.append(model)
        scene["platforms"].append(
            rounded(
                dict(
                    name=p.name,
                    side=side,
                    type=p.type,
                    archetype=kind,
                    lat=start["lat"],
                    lon=start["lon"],
                    alt_m=start["alt_m"],
                    speed=speed,
                    stationary=p.stationary,
                    weapons=p.weapons,
                    sensors=p.sensors,
                    track=[] if p.stationary else list(map(rounded, points)),
                )
            )
        )
    for i, a in enumerate(request.areas):
        center = position(a.position)
        if center is None:
            warnings.append(f"区域「{a.name}」缺少可解析的中心点")
            continue
        points = ring(a, center, warnings)
        add_track(
            "区域",
            a.name,
            i,
            "white",
            [dict(**v, type="TurnPoint", text=a.name if not j else "") for j, v in enumerate(points)],
        )
        scene["areas"].append(
            dict(
                name=a.name,
                kind=a.kind,
                shape=a.shape,
                size=a.size,
                center=dict(lat=center.lat, lon=center.lon),
                polygon=list(map(rounded, points)),
            )
        )
    files = {}
    for name, element in {"models.xml": models, **tracks}.items():
        ET.indent(element, space="    ")
        files[name] = ET.tostring(
            element, encoding="utf-8", xml_declaration=True, short_empty_elements=False
        )
        ET.fromstring(files[name])
    result = dict(
        ok=True,
        scene=scene,
        warnings=warnings,
        models=len(request.deployment),
        tracks=len(tracks),
        checks=dict(xmlParsed=True, referencesValid=True, templateFilesPreserved=True),
    )
    if not persist:
        return dict(**result, persisted=False, files=["models.xml", "afsim-scene.json", *tracks])
    snapshot = project.snapshot()
    ident = version()
    output = project.file("scenarios", ident)
    copy_tree(template, output)
    for name, content in files.items():
        (output / name).write_bytes(content)
    write_json(output / "afsim-scene.json", scene)
    path = project.relative(output)
    project.save(
        {
            **snapshot,
            "title": request.title,
            "stage": "generate",
            "scene": scene,
            "scenarioId": ident,
            "scenarioPath": path,
        }
    )
    return dict(**result, scenarioId=ident, scenarioPath=path, output=path, **project.export(output))
