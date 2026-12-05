import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA_PATH = Path("data/golf-courses.json")
DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
UA = "OutdoorCameraGolfCourseCoordinateEnrichment/1.0 (one-time repository data correction)"
results = []
last_request = 0.0

def lookup(query):
    global last_request
    wait = 1.1 - (time.monotonic() - last_request)
    if wait > 0:
        time.sleep(wait)
    params = urllib.parse.urlencode({
        "q": query, "format": "jsonv2", "limit": 5,
        "countrycodes": "kr", "addressdetails": 1,
        "accept-language": "ko"
    })
    url = "https://nominatim.openstreetmap.org/search?" + params
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json"
    })
    last_request = time.monotonic()
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))

def course_query(course):
    address = str(course.get("address") or "").strip()
    name = str(course.get("name") or "").strip()
    # Query the named golf club together with its registered Korean address.
    return f"{name} {address} 대한민국".strip()

for course in DATA.get("courses", []):
    coords = course.get("coordinates") or {}
    if coords.get("latitude") is not None and coords.get("longitude") is not None:
        continue
    query = course_query(course)
    if not course.get("address"):
        results.append({"id": course.get("id"), "name": course.get("name"), "status": "missing-address"})
        continue
    try:
        matches = lookup(query)
        selected = None
        # Prefer an explicit golf-course feature or a result whose name contains the club name.
        normalized_name = str(course.get("name") or "").replace(" ", "").lower()
        for item in matches:
            display = str(item.get("display_name") or "").replace(" ", "").lower()
            is_golf_feature = item.get("class") == "leisure" and item.get("type") in ("golf_course", "sports_centre")
            name_match = normalized_name and normalized_name in display
            if is_golf_feature or name_match:
                selected = item
                break
        if selected is None and len(matches) == 1:
            candidate = matches[0]
            # Do not accept broad administrative-area matches as a golf-course coordinate.
            if candidate.get("type") not in ("administrative", "county", "city", "town", "village", "municipality", "state"):
                selected = candidate
        if selected:
            course["coordinates"] = {
                "latitude": float(selected["lat"]),
                "longitude": float(selected["lon"])
            }
            course["coordinatesSource"] = "OpenStreetMap Nominatim"
            course["coordinatesAttribution"] = "© OpenStreetMap contributors"
            course["coordinatesQuery"] = query
            course["coordinatesQuality"] = "name-or-golf-feature-match"
            results.append({"id": course.get("id"), "name": course.get("name"), "status": "geocoded",
                            "lat": selected["lat"], "lon": selected["lon"],
                            "feature": selected.get("class") + "/" + selected.get("type") if selected.get("class") else selected.get("type")})
        else:
            results.append({"id": course.get("id"), "name": course.get("name"), "status": "no-confident-match"})
    except Exception as exc:
        results.append({"id": course.get("id"), "name": course.get("name"), "status": "lookup-error", "error": str(exc)[:200]})

DATA["updatedAt"] = datetime.now(timezone.utc).date().isoformat()
DATA_PATH.write_text(json.dumps(DATA, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
report = {
    "generatedAt": datetime.now(timezone.utc).isoformat(),
    "provider": "OpenStreetMap Nominatim",
    "attribution": "© OpenStreetMap contributors",
    "policy": "One-time sequential geocoding only; maximum one request per second; all successful results cached in golf-courses.json.",
    "results": results,
    "summary": {
        "attempted": len(results),
        "geocoded": sum(x["status"] == "geocoded" for x in results),
        "noConfidentMatch": sum(x["status"] == "no-confident-match" for x in results),
        "errors": sum(x["status"] == "lookup-error" for x in results)
    }
}
Path("golf-course-geocoding-results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report["summary"], ensure_ascii=False))
