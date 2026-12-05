import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

WORKER = "https://outdoor-camera-stream-proxy.endy7977.workers.dev/cctv"
DB = Path("data/golf-courses.json")

def find_rows(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, list) and value and any(isinstance(x, dict) and any(k.lower() in x for k in ("cctvurl", "url")) for x in value):
                return value
        for value in obj.values():
            found = find_rows(value)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find_rows(value)
            if found is not None:
                return found
    return None

def pick(row, *names):
    lower = {str(k).lower(): v for k, v in row.items()}
    for name in names:
        if name.lower() in lower:
            return lower[name.lower()]
    return None

db = json.loads(DB.read_text(encoding="utf-8"))
courses = [c for c in db["courses"] if isinstance(c.get("coordinates"), dict)
           and c["coordinates"].get("longitude") is not None
           and c["coordinates"].get("latitude") is not None]
print(f"COURSES_WITH_COORDINATES={len(courses)}")
total = 0
for course in courses:
    lon = float(course["coordinates"]["longitude"])
    lat = float(course["coordinates"]["latitude"])
    params = {
        "minX": f"{lon-0.08:.6f}", "maxX": f"{lon+0.08:.6f}",
        "minY": f"{lat-0.08:.6f}", "maxY": f"{lat+0.08:.6f}"
    }
    for road_type, label in (("ex", "EXPRESSWAY"), ("its", "NATIONAL_ROAD")):
        url = WORKER + "?" + urllib.parse.urlencode({**params, "type": road_type})
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "OutdoorCamera-CCTV-Discovery/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=35) as response:
                raw = response.read().decode("utf-8")
                payload = json.loads(raw)
        except Exception as exc:
            print(f"API_ERROR course={course['id']} type={label} error={type(exc).__name__}:{exc}")
            continue
        if isinstance(payload, dict) and payload.get("error"):
            print(f"API_ERROR course={course['id']} type={label} error={payload['error']}")
            continue
        rows = find_rows(payload) or []
        found = 0
        for row in rows:
            name = pick(row, "cctvname", "CCTVName", "name") or "unnamed"
            stream = pick(row, "cctvurl", "CCTVurl", "url")
            x = pick(row, "coordx", "CoordX", "longitude")
            y = pick(row, "coordy", "CoordY", "latitude")
            fmt = pick(row, "cctvformat", "CCTVFormat", "format")
            ctype = pick(row, "cctvtype", "CCTVType", "type")
            if not stream:
                continue
            host = urllib.parse.urlparse(str(stream)).hostname or "unknown-host"
            total += 1
            found += 1
            print(f"CANDIDATE course={course['id']} road={label} name={str(name)[:80]!r} lon={x} lat={y} format={fmt} type={ctype} host={host}")
        print(f"RESULT course={course['id']} type={label} candidates={found}")
print(f"TOTAL_STREAM_CANDIDATES={total}")
