import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA_PATH = Path("data/golf-courses.json")
DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
API_KEY = os.environ.get("KAKAO_REST_API_KEY", "").strip()
if not API_KEY:
    raise SystemExit(
        "KAKAO_REST_API_KEY is missing. Add the Kakao REST API key as a GitHub Actions repository secret."
    )
results = []
fatal_api_error = False
last_request = 0.0

def request_json(url, headers):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Kakao HTTP {exc.code}: {body[:1200] or exc.reason}"
        ) from exc

def lookup(query):
    global last_request
    wait = 0.12 - (time.monotonic() - last_request)
    if wait > 0:
        time.sleep(wait)
    params = urllib.parse.urlencode({"query": query, "analyze_type": "similar", "size": 10})
    url = "https://dapi.kakao.com/v2/local/search/address.json?" + params
    data = request_json(url, {"Authorization": "KakaoAK " + API_KEY, "User-Agent": "OutdoorCamera/1.0"})
    last_request = time.monotonic()
    return data.get("documents", [])

def lookup_place(name, address):
    global last_request
    query = name
    params = urllib.parse.urlencode({"query": query, "size": 15})
    url = "https://dapi.kakao.com/v2/local/search/keyword.json?" + params
    data = request_json(url, {"Authorization": "KakaoAK " + API_KEY, "User-Agent": "OutdoorCamera/1.0"})
    last_request = time.monotonic()
    docs = data.get("documents", [])
    # Require exact normalized course-name match, or a very strong address match.
    norm = lambda value: "".join(str(value or "").lower().split()).replace("컨트리클럽", "cc").replace("골프클럽", "cc")
    target = norm(name)
    for doc in docs:
        place_name = norm(doc.get("place_name"))
        if target and (target in place_name or place_name in target):
            return float(doc["y"]), float(doc["x"]), "kakao-place-name-match"
    return None

for course in DATA.get("courses", []):
    coords = course.get("coordinates") or {}
    if coords.get("latitude") is not None and coords.get("longitude") is not None:
        continue
    name = str(course.get("name") or "").strip()
    address = str(course.get("address") or "").strip()
    if not name or not address:
        results.append({"id": course.get("id"), "name": name, "status": "missing-name-or-address"})
        continue
    try:
        # Prefer Kakao place search, since it resolves golf-course facilities rather than only nearby street addresses.
        place = lookup_place(name, address)
        if place:
            lat, lon, quality = place
            course["coordinates"] = {"latitude": lat, "longitude": lon}
            course["coordinatesSource"] = "Kakao Local keyword search"
            course["coordinatesQuality"] = quality
            course["coordinatesQuery"] = name
            results.append({"id": course.get("id"), "name": name, "status": "geocoded",
                            "latitude": lat, "longitude": lon, "quality": quality})
            continue

        # Address fallback: strip detailed building/lot suffix when possible, then require a single confident match.
        query = address
        docs = lookup(query)
        if not docs:
            query = " ".join(address.split()[:3])
            docs = lookup(query)
        selected = None
        if docs:
            # First exact road/lot address match; otherwise accept only a single document.
            compact = lambda value: "".join(str(value or "").split())
            for doc in docs:
                addr = doc.get("road_address") or doc.get("address") or {}
                addr_name = addr.get("address_name", "")
                if compact(addr_name) and (compact(addr_name) in compact(address) or compact(address) in compact(addr_name)):
                    selected = doc
                    break
            if selected is None and len(docs) == 1:
                selected = docs[0]
        if selected:
            lat, lon = float(selected["y"]), float(selected["x"])
            course["coordinates"] = {"latitude": lat, "longitude": lon}
            course["coordinatesSource"] = "Kakao Local address search"
            course["coordinatesQuality"] = "unique-address-match"
            course["coordinatesQuery"] = query
            results.append({"id": course.get("id"), "name": name, "status": "geocoded",
                            "latitude": lat, "longitude": lon, "quality": "unique-address-match"})
        else:
            results.append({"id": course.get("id"), "name": name, "status": "no-confident-match"})
    except Exception as exc:
        error_text = str(exc)
        results.append({"id": course.get("id"), "name": name, "status": "lookup-error", "error": error_text[:1400]})
        if "Kakao HTTP 401:" in error_text or "Kakao HTTP 403:" in error_text:
            fatal_api_error = True
            print("Kakao API authorization/service error detected; stopping geocoding early.")
            break

DATA["updatedAt"] = datetime.now(timezone.utc).date().isoformat()
DATA_PATH.write_text(json.dumps(DATA, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
summary = {
    "attempted": len(results),
    "geocoded": sum(x["status"] == "geocoded" for x in results),
    "noConfidentMatch": sum(x["status"] == "no-confident-match" for x in results),
    "errors": sum(x["status"] == "lookup-error" for x in results)
}
report = {
    "generatedAt": datetime.now(timezone.utc).isoformat(),
    "provider": "Kakao Local REST API",
    "summary": summary,
    "results": results
}
Path("golf-course-geocoding-results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False))
if fatal_api_error:
    raise SystemExit("Kakao API authorization/service is not enabled for this key. See golf-course-geocoding-results.json for the full response body.")
