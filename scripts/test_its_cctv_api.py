import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

WORKER = "https://outdoor-camera-stream-proxy.endy7977.workers.dev"
DB = json.loads(Path("data/golf-courses.json").read_text(encoding="utf-8"))
COURSE_ID = "hallim-yongin"
CAMERA_NAME = "[국도45호선] 용인 원덕성교"
course = next(c for c in DB["courses"] if c["id"] == COURSE_ID)
camera = next(c for c in course["roadCameras"] if c["name"] == CAMERA_NAME)
coord = camera["coordinates"]
lon = float(coord["longitude"])
lat = float(coord["latitude"])
print(f"TARGET course={course['name']} camera={camera['name']} lon={lon} lat={lat}")
print("STORED_SOURCE_URL_PRESENT=YES")

def request(url, headers=None, timeout=30, read_limit=500):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            body = response.read(read_limit)
            return response.status, response.headers.get("Content-Type"), body.decode("utf-8", errors="replace")
    except Exception as exc:
        status = getattr(exc, "code", None)
        body = ""
        if hasattr(exc, "read"):
            try:
                body = exc.read(500).decode("utf-8", errors="replace")
            except Exception:
                pass
        return status or type(exc).__name__, getattr(exc, "headers", {}).get("Content-Type") if getattr(exc, "headers", None) else None, body or str(exc)

# Ask ITS for a fresh listing around this one known camera. No golf-course
# coordinates are involved; the stored coordinates belong to the CCTV itself.
bounds = {
    "minX": f"{lon - 0.08:.6f}", "maxX": f"{lon + 0.08:.6f}",
    "minY": f"{lat - 0.08:.6f}", "maxY": f"{lat + 0.08:.6f}",
    "type": "its",
}
api_url = WORKER + "/cctv?" + urllib.parse.urlencode(bounds)
api_status = api_type = api_body = None
for attempt in range(1, 4):
    api_status, api_type, api_body = request(
        api_url,
        {"Accept": "application/json", "User-Agent": "OutdoorCamera-OneCamera-Diagnostic/1.0"},
        read_limit=8_000_000,
    )
    print(f"ITS_API_ATTEMPT_{attempt}_STATUS={api_status} CONTENT_TYPE={api_type}")
    if api_status == 200:
        break
    if attempt < 3:
        import time
        time.sleep(attempt * 5)
print(f"ITS_API_HTTP_STATUS={api_status} CONTENT_TYPE={api_type}")
try:
    payload = json.loads(api_body)
except Exception:
    print(f"ITS_API_BODY_PREVIEW={api_body[:400]!r}")
    raise SystemExit("ITS API response was not JSON or could not be read.")

if isinstance(payload, dict) and payload.get("error"):
    print(f"ITS_API_ERROR_DETAIL={json.dumps(payload, ensure_ascii=False)}")
    print("FALLBACK_TESTING_STORED_SOURCE_URL=YES")
    source = camera["sourceUrl"]
    direct_status, direct_type, direct_body = request(source, {
        "Accept": "application/vnd.apple.mpegurl, application/x-mpegURL, */*",
        "Referer": "https://www.its.go.kr/map/cctv",
        "Origin": "https://www.its.go.kr",
        "User-Agent": "Mozilla/5.0 OutdoorCameraStreamProxy",
    })
    print(f"STORED_DIRECT_STATUS={direct_status} CONTENT_TYPE={direct_type} BODY={direct_body[:300]!r}")
    proxied = WORKER + "/?url=" + urllib.parse.quote(source, safe="")
    proxy_status, proxy_type, proxy_body = request(proxied, {
        "Accept": "application/vnd.apple.mpegurl, application/x-mpegURL, */*",
        "User-Agent": "Mozilla/5.0 OutdoorCameraStreamProxy",
    })
    print(f"STORED_PROXY_STATUS={proxy_status} CONTENT_TYPE={proxy_type} BODY={proxy_body[:300]!r}")
    raise SystemExit("ITS API did not return CCTV data; stored stream checks completed.")

def flatten(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from flatten(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from flatten(value)

def get(row, *keys):
    lowered = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        value = lowered.get(key.lower())
        if value not in (None, ""):
            return value
    return None

matches = []
for row in flatten(payload):
    raw = get(row, "cctvurl", "url", "videoUrl", "video_url")
    name = str(get(row, "cctvname", "name", "cctv_nm") or "")
    x = get(row, "coordx", "longitude", "lon", "x")
    y = get(row, "coordy", "latitude", "lat", "y")
    if not raw or x is None or y is None:
        continue
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        continue
    distance = 6371 * 2 * math.asin(math.sqrt(
        math.sin(math.radians(y-lat)/2)**2 +
        math.cos(math.radians(lat))*math.cos(math.radians(y))*math.sin(math.radians(x-lon)/2)**2
    ))
    if distance <= 0.5 or ("원덕성교" in name):
        source = str(raw).strip()
        if "!hls" not in source.lower() and ".m3u8" not in source.lower():
            source = source.rstrip("/") + "/ZS/ZSze!hls"
        matches.append((distance, name, source, x, y))

matches.sort(key=lambda item: item[0])
print(f"NEARBY_MATCH_COUNT={len(matches)}")
if not matches:
    raise SystemExit("ITS API returned no matching camera within 500m; no existing data was changed.")

for index, (distance, name, source, x, y) in enumerate(matches[:5], 1):
    print(f"CANDIDATE_{index} name={name!r} distance_km={distance:.3f} lon={x} lat={y}")
    print(f"CANDIDATE_{index}_URL_HOST_PATH={urllib.parse.urlsplit(source).netloc}/[REDACTED]")
    direct_status, direct_type, direct_body = request(source, {
        "Accept": "application/vnd.apple.mpegurl, application/x-mpegURL, */*",
        "Referer": "https://www.its.go.kr/map/cctv",
        "Origin": "https://www.its.go.kr",
        "User-Agent": "Mozilla/5.0 OutdoorCameraStreamProxy",
    })
    print(f"CANDIDATE_{index}_DIRECT_STATUS={direct_status} CONTENT_TYPE={direct_type} BODY={direct_body[:120]!r}")
    proxied = WORKER + "/?url=" + urllib.parse.quote(source, safe="")
    proxy_status, proxy_type, proxy_body = request(proxied, {
        "Accept": "application/vnd.apple.mpegurl, application/x-mpegURL, */*",
        "User-Agent": "Mozilla/5.0 OutdoorCameraStreamProxy",
    })
print(f"CANDIDATE_{index}_PROXY_STATUS={proxy_status} CONTENT_TYPE={proxy_type} IS_HLS_PLAYLIST={proxy_body.lstrip().startswith(chr(35) + 'EXTM3U')} BODY={proxy_body[:240]!r}")

print("DIAGNOSTIC_COMPLETE_EXISTING_GOLF_COURSE_DATA_UNCHANGED=YES")
