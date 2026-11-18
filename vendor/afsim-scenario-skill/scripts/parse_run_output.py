#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parse AFSIM mission.exe output into structured analysis JSON.

Accepts either:
  - an events.evt file produced by WSF event_output (rich events), or
  - a plain mission.exe stdout/stderr log (tolerated: no events found -> empty result).

Output (stdout, JSON):
  {
    "ok": true,
    "events": [ {time, type, tracker?, target?, raw} ... ],   # significant, capped
    "summary": { totalEvents, byType, detections, weaponEvents, platformsLost,
                 simulationDuration, truncated },
    "platforms": [ {name, side?, finalStatus} ]
  }

Usage:
  py parse_run_output.py --input events.evt [--scene afsim-scene.json] [--max-events 500]
"""

from __future__ import annotations

import argparse
import json
import re
import sys

EVENT_START = re.compile(r"^\s*(\d+(?:\.\d+)?)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+(.*))?$")
DETECTION_TYPES = ("SENSOR_TRACK_INITIATED",)
WEAPON_PREFIX = "WEAPON_"
LIFECYCLE_TYPES = ("PLATFORM_ADDED", "PLATFORM_DELETED", "PLATFORM_INITIALIZED")
CAP_DEFAULT = 500


def parse_stream(text: str) -> list[dict]:
    """Split raw output into logical events (lines ending with \\ continue)."""
    events: list[dict] = []
    current: list[str] = []
    pending_time: float | None = None
    pending_type: str | None = None

    def flush():
        if pending_time is None or pending_type is None:
            return
        raw = " ".join(line.rstrip("\\").strip() for line in current if line.strip())
        raw = re.sub(r"\s+", " ", raw).strip()
        event = {"time": pending_time, "type": pending_type, "raw": raw}
        if pending_type in DETECTION_TYPES:
            parts = raw.split(" ")
            # raw = <time> <type> <tracker> <target> Sensor: ...
            if len(parts) >= 5:
                event["tracker"] = parts[2]
                event["target"] = parts[3]
        events.append(event)

    for line in text.splitlines():
        if not line.strip():
            continue
        match = EVENT_START.match(line)
        if match:
            flush()
            pending_time = float(match.group(1))
            pending_type = match.group(2)
            current = [line]
        elif pending_type is not None:
            current.append(line)
    flush()
    return events


def classify(events: list[dict]) -> tuple[dict, list[dict], list[dict]]:
    by_type: dict[str, int] = {}
    detections = 0
    weapon_events = 0
    platforms_lost: list[str] = []
    platforms_added: list[str] = []
    significant: list[dict] = []
    max_time = 0.0

    for event in events:
        etype = event["type"]
        by_type[etype] = by_type.get(etype, 0) + 1
        max_time = max(max_time, event["time"])
        if etype in DETECTION_TYPES:
            detections += 1
        if etype.startswith(WEAPON_PREFIX) or "WEAPON" in etype:
            weapon_events += 1
        if etype == "PLATFORM_DELETED":
            parts = event.get("raw", "").split(" ")
            if len(parts) >= 3:
                platforms_lost.append(parts[2])
        if etype == "PLATFORM_ADDED":
            parts = event.get("raw", "").split(" ")
            if len(parts) >= 3:
                platforms_added.append(parts[2])
        if (
            etype in DETECTION_TYPES
            or etype.startswith(WEAPON_PREFIX)
            or etype in ("PLATFORM_ADDED", "PLATFORM_DELETED")
            or etype == "SIMULATION_STARTING"
        ):
            significant.append(event)

    summary = {
        "totalEvents": len(events),
        "byType": dict(sorted(by_type.items(), key=lambda kv: -kv[1])),
        "detections": detections,
        "weaponEvents": weapon_events,
        "simulationDuration": max_time,
    }

    # PLATFORM_DELETED fires both at route completion (expected without weapon
    # modeling) and on combat loss (future WEAPON_* linkage). v1 has no weapon
    # modeling, so deletions are treated as route completion, not loss;
    # platformsLost becomes meaningful once weapons are added.
    platforms_deleted: list[str] = []
    for event in events:
        if event["type"] == "PLATFORM_DELETED":
            parts = event.get("raw", "").split(" ")
            if len(parts) >= 3 and parts[2] not in platforms_deleted:
                platforms_deleted.append(parts[2])
    summary["platformsDeleted"] = len(platforms_deleted)
    summary["platformsLost"] = 0
    return summary, significant, platforms_deleted


def platform_table(events: list[dict], platforms_lost: list[str], scene_path: str | None) -> list[dict]:
    sides: dict[str, str] = {}
    if scene_path:
        try:
            with open(scene_path, encoding="utf-8") as handle:
                scene = json.load(handle)
            for platform in scene.get("platforms", []):
                if platform.get("name"):
                    sides[platform["name"]] = platform.get("side", "")
        except (OSError, ValueError):
            pass

    # WSF instance names are sanitized (red_air_1); map back to scene names by index order.
    ordered_names: list[str] = []
    for event in events:
        if event["type"] == "PLATFORM_ADDED":
            parts = event.get("raw", "").split(" ")
            if len(parts) >= 3 and parts[2] not in ordered_names:
                ordered_names.append(parts[2])

    table = []
    for index, instance in enumerate(ordered_names):
        lost = instance in platforms_lost
        row = {
            "name": instance,
            "finalStatus": "deleted" if lost else "active",
        }
        if sides:
            values = list(sides.values())
            if index < len(values):
                row["side"] = values[index]
            scene_names = list(sides.keys())
            if index < len(scene_names):
                row["planningName"] = scene_names[index]
        table.append(row)
    return table


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse mission.exe output into analysis JSON")
    parser.add_argument("--input", required=True, help="events.evt or stdout/stderr log path")
    parser.add_argument("--scene", help="optional afsim-scene.json to enrich platform sides")
    parser.add_argument("--max-events", type=int, default=CAP_DEFAULT, help="cap on significant events list")
    args = parser.parse_args()

    try:
        with open(args.input, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"无法读取输入：{exc}"}, ensure_ascii=False))
        return

    events = parse_stream(text)
    summary, significant, platforms_lost = classify(events)
    truncated = len(significant) > args.max_events
    result = {
        "ok": True,
        "events": significant[: args.max_events],
        "summary": {**summary, "truncated": truncated},
        "platforms": platform_table(events, platforms_lost, args.scene),
    }
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
