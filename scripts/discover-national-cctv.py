import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

WORKER = os.environ.get("CCTV_WORKER", "https://outdoor-camera-stream-proxy.endy7977.workers.dev").rstrip("/")
DATA_PATH = Path("data/golf-courses.json")
REPORT_PATH = Path("cctv-discovery-results.json")
DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
RUNTIME_COORDS_PATH = Path("golf-course-runtime-coordinates.json")
RUNTIME_COORDS = json.loads(RUNTIME_COORDS_PATH.read_text(encoding="utf-8")) if RUNTIME_COORDS_PATH.exists() else {}
COURSE_IDS = {
    value.strip()
    for value in os.environ.get("COURSE_IDS", "").split(",")
    if value.strip()
}
def registered_camera_count(course):
    return len(course.get("webcams") or []) + len(course.get("roadCameras") or [])

# Kakao coordinates are runtime-only and are used solely to select nearby cameras.
# Courses that already have three cameras are left untouched.
COURSES = [
    c for c in DATA.get("courses", [])
    if (not COURSE_IDS or c.get("id") in COURSE_IDS)
    and registered_camera_count(c) < 3
    and c.get("id") in RUNTIME_COORDS
]

# Query a small number of padded geographic tiles instead of calling the API
# twice for every golf course. This greatly reduces load on the ITS service.
TILE_SIZE = 1.5
TILE_PADDING = 0.15
MAX_WORKERS = 2
REQUEST_TIMEOUT = 30
REQUEST_ATTEMPTS = 4
MAX_DISTANCE_KM = 5.0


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
        except urllib.error.HTTPError as exc:
            try:
                exc.response_preview = exc.read(1200).decode("utf-8", errors="replace")
            except Exception:
                exc.response_preview = ""
            last_error = exc
            # An authorization failure will not be fixed by retrying the same key.
            if exc.code in (401, 403):
                raise
            if attempt + 1 < REQUEST_ATTEMPTS:
                time.sleep(2 ** (attempt + 1))
        except Exception as exc:
            last_error = exc
            if attempt + 1 < REQUEST_ATTEMPTS:
                time.sleep(2 ** (attempt + 1))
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
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def hls_url(raw):
    value = str(raw).strip()
    if not value.startswith(("http://", "https://")):
        return None
    if "!hls" not in value.lower() and ".m3u8" not in value.lower():
        value = value.rstrip("/") + "/ZS/ZSze!hls"
    return value


def proxied(url):
    return WORKER + "/?url=" + urllib.parse.quote(url, safe="")


def tile_for(lat, lon):
    # Tile origins are anchored to the Korean coverage area.
    ix = math.floor((lon - 124.0) / TILE_SIZE)
    iy = math.floor((lat - 33.0) / TILE_SIZE)
    return ix, iy


def tile_bounds(tile):
    ix, iy = tile
    core_min_x = 124.0 + ix * TILE_SIZE
    core_min_y = 33.0 + iy * TILE_SIZE
    min_x = max(124.0, core_min_x - TILE_PADDING)
    max_x = min(132.0, core_min_x + TILE_SIZE + TILE_PADDING)
    min_y = max(33.0, core_min_y - TILE_PADDING)
    max_y = min(39.5, core_min_y + TILE_SIZE + TILE_PADDING)
    return min_x, max_x, min_y, max_y


def parse_candidates(payload, label):
    candidates = []
    if isinstance(payload, dict) and payload.get("error"):
        raise RuntimeError(str(payload.get("error"))[:300])
    for item in flatten(payload):
        raw = get_field(item, ["cctvurl", "cctvUrl", "url", "videoUrl", "video_url"])
        name = get_field(item, ["cctvname", "cctvName", "name", "cctv_nm"])
        if not raw or not isinstance(raw, str):
            continue
        try:
            x = float(get_field(item, ["coordx", "coordX", "longitude", "lon", "x"]))
            y = float(get_field(item, ["coordy", "coordY", "latitude", "lat", "y"]))
        except (TypeError, ValueError):
            continue
        stream = hls_url(raw)
        if not stream:
            continue
        candidates.append({
            "name": str(name or f"{label} CCTV"),
            "roadType": label,
            "sourceUrl": stream,
            "coordinates": {"longitude": x, "latitude": y},
        })
    return candidates


def discover_tile(tile):
    min_x, max_x, min_y, max_y = tile_bounds(tile)
    all_candidates = []
    errors = []
    for road_type, label in (("ex", "고속도로"), ("its", "국도")):
        params = {
            "minX": min_x, "maxX": max_x,
            "minY": min_y, "maxY": max_y,
            "type": road_type,
        }
        endpoint = WORKER + "/cctv?" + urllib.parse.urlencode(params)
        try:
            payload = get_json(endpoint)
            all_candidates.extend(parse_candidates(payload, label))
        except urllib.error.HTTPError as exc:
            errors.append({
                "tile": list(tile), "roadType": label,
                "status": "http-error", "httpStatus": exc.code,
                "error": str(exc)[:300],
                "responsePreview": getattr(exc, "response_preview", "")[:1200],
            })
        except Exception as exc:
            errors.append({
                "tile": list(tile), "roadType": label,
                "status": "request-failed", "error": str(exc)[:300],
            })
    return tile, all_candidates, errors


# Group courses into geographic tiles so the ITS API is queried once per tile/type.
courses_by_tile = {}
for course in COURSES:
    lat = float(RUNTIME_COORDS[course["id"]]["latitude"])
    lon = float(RUNTIME_COORDS[course["id"]]["longitude"])
    if 33 <= lat <= 39.5 and 124 <= lon <= 132:
        courses_by_tile.setdefault(tile_for(lat, lon), []).append(course)

tiles = sorted(courses_by_tile)
tile_data = {}
results = []
completed = 0
with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
    futures = {pool.submit(discover_tile, tile): tile for tile in tiles}
    for future in as_completed(futures):
        tile = futures[future]
        try:
            tile_key, candidates, errors = future.result()
            tile_data[tile_key] = candidates
            results.extend(errors)
        except Exception as exc:
            tile_data[tile] = []
            results.append({
                "tile": list(tile), "status": "tile-failed",
                "error": str(exc)[:300],
            })
        completed += 1
        print(f"Progress: {completed}/{len(tiles)} geographic tiles", flush=True)


# Retry only failed tile/road-type requests. Successful responses are retained,
# so a transient ITS 502/522 does not force a full rediscovery or replace cameras.
retry_recovered = []
for retry_round in range(1, 3):
    pending = list(results)
    if not pending:
        break
    still_failed = []
    for failure in pending:
        tile = tuple(failure.get("tile") or [])
        road_label = failure.get("roadType")
        if len(tile) != 2 or road_label not in ("고속도로", "국도"):
            still_failed.append(failure)
            continue
        min_x, max_x, min_y, max_y = tile_bounds(tile)
        road_type = "ex" if road_label == "고속도로" else "its"
        params = {
            "minX": min_x, "maxX": max_x,
            "minY": min_y, "maxY": max_y,
            "type": road_type,
        }
        endpoint = WORKER + "/cctv?" + urllib.parse.urlencode(params)
        try:
            payload = get_json(endpoint)
            tile_data.setdefault(tile, []).extend(parse_candidates(payload, road_label))
            retry_recovered.append({
                "tile": list(tile), "roadType": road_label,
                "retryRound": retry_round, "status": "recovered",
            })
        except urllib.error.HTTPError as exc:
            try:
                exc.response_preview = exc.read(1200).decode("utf-8", errors="replace")
            except Exception:
                exc.response_preview = ""
            still_failed.append({
                "tile": list(tile), "roadType": road_label,
                "status": "http-error", "httpStatus": exc.code,
                "error": str(exc)[:300],
                "responsePreview": getattr(exc, "response_preview", "")[:1200],
                "retryRound": retry_round,
            })
        except Exception as exc:
            still_failed.append({
                "tile": list(tile), "roadType": road_label,
                "status": "request-failed", "error": str(exc)[:300],
                "retryRound": retry_round,
            })
        time.sleep(1)
    results = still_failed
    print(
        f"ITS failed-request retry {retry_round}: "
        f"{len(retry_recovered)} recovered, {len(results)} still failing",
        flush=True,
    )


added = []
for tile, tile_courses in courses_by_tile.items():
    candidates = tile_data.get(tile, [])
    for course in tile_courses:
        lat = float(RUNTIME_COORDS[course["id"]]["latitude"])
        lon = float(RUNTIME_COORDS[course["id"]]["longitude"])
        nearby = []
        for item in candidates:
            x = item["coordinates"]["longitude"]
            y = item["coordinates"]["latitude"]
            distance = haversine(lat, lon, y, x)
            if distance <= MAX_DISTANCE_KM:
                nearby.append({**item, "distanceKm": round(distance, 3)})

        # Remove duplicates by stream URL or rounded camera coordinates.
        unique = {}
        for item in nearby:
            key = (
                item["sourceUrl"],
                round(item["coordinates"]["longitude"], 4),
                round(item["coordinates"]["latitude"], 4),
            )
            if key not in unique or item["distanceKm"] < unique[key]["distanceKm"]:
                unique[key] = item
        nearby = sorted(unique.values(), key=lambda item: item["distanceKm"])

        course.setdefault("roadCameras", [])
        slots = max(0, 3 - len(course.get("webcams", [])) - len(course["roadCameras"]))
        existing_urls = {old.get("sourceUrl") for old in course["roadCameras"]}
        existing_coords = {
            (
                round(float(old.get("coordinates", {}).get("longitude", 0)), 4),
                round(float(old.get("coordinates", {}).get("latitude", 0)), 4),
            )
            for old in course["roadCameras"] if old.get("coordinates")
        }
        for item in nearby:
            coord_key = (
                round(item["coordinates"]["longitude"], 4),
                round(item["coordinates"]["latitude"], 4),
            )
            if item["sourceUrl"] in existing_urls or coord_key in existing_coords or slots <= 0:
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
            existing_urls.add(item["sourceUrl"])
            existing_coords.add(coord_key)
            added.append({"courseId": course["id"], "courseName": course["name"], **item})
            slots -= 1
        if course["roadCameras"]:
            course["cameraStatus"] = "nearby-road-cctv"

# Save a diagnostic report even when the upstream API rejects authorization.
auth_errors = [x for x in results if x.get("httpStatus") in (401, 403)]
report = {
    "generatedAt": datetime.now(timezone.utc).isoformat(),
    "coursesEligibleForSelection": len(COURSES),
    "coursesWithThreeExistingCamerasSkipped": sum(1 for c in DATA.get("courses", []) if registered_camera_count(c) >= 3),
    "geographicTiles": len(tiles),
    "apiRequestsExpected": len(tiles) * 2,
    "queryConcurrency": MAX_WORKERS,
    "requestTimeoutSeconds": REQUEST_TIMEOUT,
    "requestAttempts": REQUEST_ATTEMPTS,
    "retryBackoffSeconds": [2, 4, 8],
    "maxNearbyDistanceKm": MAX_DISTANCE_KM,
    "registrationRule": "Only national expressway/national-road ITS API feeds; no local-government CCTV. API-listed cameras are registered without browser playback verification, as requested.",
    "added": added,
    "results": results,
    "retryRecovered": retry_recovered,
    "summary": {
        "tilesQueried": len(tiles),
        "newCameras": len(added),
        "requestErrors": len(results),
        "retryRecovered": len(retry_recovered),
        "authorizationErrors": len(auth_errors),
    },
}
REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
if added:
    DATA["updatedAt"] = datetime.now(timezone.utc).date().isoformat()
    DATA_PATH.write_text(json.dumps(DATA, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

print(json.dumps(report["summary"], ensure_ascii=False))
if auth_errors:
    raise SystemExit(
        "ITS API authorization failed (401/403). Diagnostic report saved; verify the ITS_CCTV_API_KEY secret and ITS API key/IP authorization."
    )
