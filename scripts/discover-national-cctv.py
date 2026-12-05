import json
import math
import os
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

WORKER = os.environ.get("CCTV_WORKER", "https://outdoor-camera-stream-proxy.endy7977.workers.dev").rstrip("/")
DATA_PATH = Path("data/golf-courses.json")
DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
COURSES = [c for c in DATA.get("courses", []) if isinstance(c.get("coordinates"), dict)
           and c["coordinates"].get("latitude") is not None
           and c["coordinates"].get("longitude") is not None]

# Keep concurrency bounded so the Worker and national ITS API are not overloaded.
MAX_WORKERS = 12
REQUEST_TIMEOUT = 12
REQUEST_ATTEMPTS = 2


def get_json(url):
    last_error = None
    for attempt in range(REQUEST_ATTEMPTS):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "OutdoorCamera-CCTV-Discovery/1.0",
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as res:
                return json.loads(res.read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            if attempt + 1 < REQUEST_ATTEMPTS:
                time.sleep(1)
    raise last_error


def flatten(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from flatten(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from flatten(value)


def get_field(obj, names):
    lower = {str(k).lower(): v for k, v in obj.items()}
    for name in names:
        if name.lower() in lower and lower[name.lower()] not in (None, ""):
            return lower[name.lower()]
    return None


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2-lat1), math.radians(lon2-lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 6371 * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))


def hls_url(raw):
    value = str(raw).strip()
    if not value.startswith(("http://", "https://")):
        return None
    # ITS cctvType=1 stream endpoints use this HLS playlist suffix.
    if "!hls" not in value.lower() and ".m3u8" not in value.lower():
        value = value.rstrip("/") + "/ZS/ZSze!hls"
    return value


def proxied(url):
    return WORKER + "/?url=" + urllib.parse.quote(url, safe="")


def discover_course(course):
    """Fetch both national-road feeds for one course; do not mutate shared data."""
    lat = float(course["coordinates"]["latitude"])
    lon = float(course["coordinates"]["longitude"])
    dlat = 0.045
    dlon = 0.045 / max(0.35, math.cos(math.radians(lat)))
    bounds = {"minX": lon-dlon, "maxX": lon+dlon, "minY": lat-dlat, "maxY": lat+dlat}
    candidates = []
    errors = []

    for road_type, label in (("ex", "고속도로"), ("its", "국도")):
        endpoint = WORKER + "/cctv?" + urllib.parse.urlencode({**bounds, "type": road_type})
        try:
            payload = get_json(endpoint)
            if isinstance(payload, dict) and payload.get("error"):
                errors.append({
                    "courseId": course["id"], "courseName": course["name"],
                    "roadType": label, "status": "api-error",
                    "error": payload.get("error"),
                })
                continue

            for item in flatten(payload):
                raw = get_field(item, ["cctvurl", "cctvUrl", "url", "videoUrl", "video_url"])
                name = get_field(item, ["cctvname", "cctvName", "name", "cctv_nm"])
                if not raw or not isinstance(raw, str):
                    continue
                try:
                    x = float(get_field(item, ["coordx", "coordX", "longitude", "lon", "x"]))
                    y = float(get_field(item, ["coordy", "coordY", "latitude", "lat", "y"]))
                except (TypeError, ValueError):
                    x = y = None
                if x is None or y is None:
                    continue
                distance = haversine(lat, lon, y, x)
                if distance > 8:
                    continue
                stream = hls_url(raw)
                if not stream:
                    continue
                candidates.append({
                    "name": str(name or f"{label} CCTV"),
                    "roadType": label,
                    "sourceUrl": stream,
                    "coordinates": {"longitude": x, "latitude": y},
                    "distanceKm": round(distance, 3),
                })
        except Exception as exc:
            errors.append({
                "courseId": course["id"], "courseName": course["name"],
                "roadType": label, "status": "request-failed",
                "error": str(exc)[:240],
            })

    return course["id"], candidates, errors


# Fetch course areas concurrently; merge results on the main thread in original order.
discovered = {}
results = []
completed = 0
with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
    futures = {pool.submit(discover_course, course): course for course in COURSES}
    for future in as_completed(futures):
        course = futures[future]
        try:
            course_id, candidates, errors = future.result()
            discovered[course_id] = candidates
            results.extend(errors)
        except Exception as exc:
            results.append({
                "courseId": course.get("id"), "courseName": course.get("name"),
                "status": "course-failed", "error": str(exc)[:240],
            })
        completed += 1
        print(f"Progress: {completed}/{len(COURSES)} courses", flush=True)

added = []
for course in COURSES:
    candidates = discovered.get(course["id"], [])
    # Closest API cameras first. Keep official golf webcams as first priority and cap total at three.
    unique = {}
    for item in candidates:
        key = (round(item["coordinates"]["longitude"], 4), round(item["coordinates"]["latitude"], 4))
        if key not in unique or item["distanceKm"] < unique[key]["distanceKm"]:
            unique[key] = item
    candidates = sorted(unique.values(), key=lambda item: item["distanceKm"])

    course.setdefault("roadCameras", [])
    slots = max(0, 3 - len(course.get("webcams", [])) - len(course["roadCameras"]))
    for item in candidates:
        exists = any(
            old.get("sourceUrl") == item["sourceUrl"] or
            (old.get("coordinates") and
             round(float(old["coordinates"].get("longitude", 0)), 4) == round(item["coordinates"]["longitude"], 4) and
             round(float(old["coordinates"].get("latitude", 0)), 4) == round(item["coordinates"]["latitude"], 4))
            for old in course["roadCameras"]
        )
        if exists or slots <= 0:
            continue
        stream = item["sourceUrl"]
        camera = {
            "name": item["name"],
            "type": "hls",
            "url": proxied(stream),
            "sourceUrl": stream,
            "sourceLabel": f"국토교통부 ITS API · {item['roadType']} 실시간 CCTV",
            "sourcePageUrl": "https://www.its.go.kr/map/cctv",
            "distanceKm": item["distanceKm"],
            "coordinates": item["coordinates"],
            "coordinatesSource": "국토교통부 ITS CCTV API",
            "cctvFormat": "HLS",
            "checkedDate": datetime.now(timezone.utc).date().isoformat(),
            "playbackStatus": "api-registered",
            "playbackCheckedDate": None,
            "registrationNote": "국토교통부 ITS API 응답으로 등록. 사용자 지침에 따라 실제 영상 재생 테스트 생략.",
        }
        course["roadCameras"].append(camera)
        added.append({"courseId": course["id"], "courseName": course["name"], **item})
        slots -= 1
    if course["roadCameras"]:
        course["cameraStatus"] = "nearby-road-cctv"

DATA["updatedAt"] = datetime.now(timezone.utc).date().isoformat()
DATA_PATH.write_text(json.dumps(DATA, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
report = {
    "generatedAt": datetime.now(timezone.utc).isoformat(),
    "coursesWithCoordinates": len(COURSES),
    "queryConcurrency": MAX_WORKERS,
    "requestTimeoutSeconds": REQUEST_TIMEOUT,
    "requestAttempts": REQUEST_ATTEMPTS,
    "registrationRule": "ITS API cameras are registered without browser playback verification, as requested. Only national expressway/national-road API feeds; no local-government CCTV.",
    "added": added,
    "results": results,
}
Path("cctv-discovery-results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "coursesWithCoordinates": len(COURSES),
    "added": len(added),
    "apiErrors": sum(x.get("status") in ("api-error", "request-failed", "course-failed") for x in results),
}, ensure_ascii=False))
