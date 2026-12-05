import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

WORKER = os.environ.get("CCTV_WORKER", "https://outdoor-camera-stream-proxy.endy7977.workers.dev")
DATA = json.loads(Path("data/golf-courses.json").read_text(encoding="utf-8"))
COURSES = [c for c in DATA.get("courses", []) if isinstance(c.get("coordinates"), dict)
           and c["coordinates"].get("latitude") is not None
           and c["coordinates"].get("longitude") is not None]

def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "OutdoorCamera-CCTV-Discovery/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read().decode("utf-8"))

def flatten(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from flatten(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from flatten(v)

def get_field(obj, names):
    lower = {str(k).lower(): v for k, v in obj.items()}
    for n in names:
        if n in lower and lower[n] not in (None, ""):
            return lower[n]
    return None

def proxied(url):
    return WORKER.rstrip("/") + "/?url=" + urllib.parse.quote(url, safe="")

def probe(url):
    if not url or not re.search(r"\.m3u8(?:$|\?)", url, re.I):
        return {"status": "not-hls"}
    try:
        req = urllib.request.Request(proxied(url), headers={"User-Agent": "Mozilla/5.0 OutdoorCameraDiscovery"})
        with urllib.request.urlopen(req, timeout=18) as res:
            body = res.read(12000).decode("utf-8", "replace")
            if res.status != 200 or "#EXTM3U" not in body:
                return {"status": "bad-playlist", "http": res.status}
            first_segment = next((line.strip() for line in body.splitlines()
                                  if line.strip() and not line.strip().startswith("#")), None)
            if first_segment:
                # Worker rewrites playlist segment URIs to its own /?url=... path.
                if first_segment.startswith("/?url="):
                    segment_proxy_url = WORKER.rstrip("/") + first_segment
                else:
                    segment_url = urllib.parse.urljoin(url, first_segment)
                    segment_proxy_url = proxied(segment_url)
                seg_req = urllib.request.Request(segment_proxy_url, headers={"User-Agent": "Mozilla/5.0 OutdoorCameraDiscovery", "Range": "bytes=0-2047"})
                with urllib.request.urlopen(seg_req, timeout=18) as seg:
                    chunk = seg.read(2048)
                    return {"status": "stream-responsive" if seg.status in (200, 206) and len(chunk) > 0 else "segment-failed",
                            "playlist_http": res.status, "segment_http": seg.status, "segment_bytes": len(chunk)}
            return {"status": "playlist-only", "playlist_http": res.status}
    except Exception as exc:
        return {"status": "probe-failed", "error": str(exc)[:240]}

results = []
for course in COURSES:
    lat = float(course["coordinates"]["latitude"])
    lon = float(course["coordinates"]["longitude"])
    # Approx. 5 km search window; longitude width adjusted by latitude.
    dlat = 0.045
    dlon = 0.045 / max(0.35, math.cos(math.radians(lat)))
    bounds = {"minX": lon-dlon, "maxX": lon+dlon, "minY": lat-dlat, "maxY": lat+dlat}
    for road_type, label in (("ex", "고속도로"), ("its", "국도")):
        query = urllib.parse.urlencode({**bounds, "type": road_type})
        endpoint = WORKER.rstrip("/") + "/cctv?" + query
        try:
            payload = get_json(endpoint)
            if isinstance(payload, dict) and payload.get("error"):
                results.append({"courseId": course["id"], "courseName": course["name"], "roadType": label,
                                "status": "api-error", "error": payload.get("error")})
                continue
            candidates = []
            for item in flatten(payload):
                name = get_field(item, ["cctvname", "cctvName", "name", "cctv_nm"])
                raw_url = get_field(item, ["cctvurl", "cctvUrl", "url", "videoUrl", "video_url"])
                fmt = str(get_field(item, ["cctvformat", "cctvFormat", "format", "type"]) or "").upper()
                if not raw_url or not isinstance(raw_url, str):
                    continue
                if ".m3u8" not in raw_url.lower() and "HLS" not in fmt:
                    continue
                try:
                    x = float(get_field(item, ["coordx", "coordX", "longitude", "lon", "x"]))
                    y = float(get_field(item, ["coordy", "coordY", "latitude", "lat", "y"]))
                except (TypeError, ValueError):
                    x = y = None
                distance = None
                if x is not None and y is not None:
                    p1, p2 = math.radians(lat), math.radians(y)
                    dp = math.radians(y-lat)
                    dl = math.radians(x-lon)
                    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
                    distance = 6371 * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
                if distance is not None and distance > 8:
                    continue
                candidates.append({"name": str(name or "이름 미확인 CCTV"), "roadType": label,
                                   "sourceUrl": raw_url, "coordinates": {"longitude": x, "latitude": y} if x is not None else None,
                                   "distanceKm": round(distance, 3) if distance is not None else None,
                                   "probe": probe(raw_url)})
            results.extend({"courseId": course["id"], "courseName": course["name"], **c} for c in candidates)
            if not candidates:
                results.append({"courseId": course["id"], "courseName": course["name"], "roadType": label,
                                "status": "no-hls-candidate"})
        except Exception as exc:
            results.append({"courseId": course["id"], "courseName": course["name"], "roadType": label,
                            "status": "request-failed", "error": str(exc)[:240]})

Path("cctv-discovery-results.json").write_text(json.dumps({
    "generatedAt": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
    "coursesWithCoordinates": len(COURSES),
    "rule": "Discovery only. stream-responsive is not browser playback verification; do not register until browser video playback is confirmed.",
    "results": results
}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"coursesWithCoordinates": len(COURSES), "results": len(results),
                  "apiErrors": sum(x.get("status") == "api-error" for x in results),
                  "requestFailures": sum(x.get("status") == "request-failed" for x in results),
                  "streamResponsive": sum(x.get("probe", {}).get("status") == "stream-responsive" for x in results)}, ensure_ascii=False))
