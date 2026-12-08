import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA = json.loads(Path("data/golf-courses.json").read_text(encoding="utf-8"))
KEY = os.getenv("KAKAO_REST_API_KEY", "").strip()
OUT = Path("golf-course-runtime-coordinates.json")
REPORT = Path("golf-course-kakao-runtime-report.json")
if not KEY:
    raise SystemExit("Missing KAKAO_REST_API_KEY")

REGION_ALIASES = {
    "경기도": ("경기",), "강원도": ("강원", "강원특별자치도"),
    "강원특별자치도": ("강원", "강원도"), "충청북도": ("충북",),
    "충청남도": ("충남",), "경상북도": ("경북",), "경상남도": ("경남",),
    "전라남도": ("전남",), "전북특별자치도": ("전북", "전라북도"),
    "제주특별자치도": ("제주",), "부산광역시": ("부산",),
    "대구광역시": ("대구",), "인천광역시": ("인천",),
}
def normalize(value):
    value = str(value or "").lower()
    value = re.sub(r"(골프앤리조트|골프&리조트|골프장|컨트리클럽|골프클럽|countryclub|golfclub|cc|gc)", "", value)
    return re.sub(r"[^0-9a-z가-힣]", "", value)
def request_json(url):
    req = urllib.request.Request(url, headers={
        "Authorization": "KakaoAK " + KEY,
        "User-Agent": "OutdoorCamera-CCTV-Selector/1.0",
    })
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))
def region_matches(course, address):
    region = str(course.get("region") or "").strip()
    if not region:
        return True
    aliases = REGION_ALIASES.get(region, ())
    return region in address or any(alias in address for alias in aliases)
def city_matches(course, address):
    city = re.sub(r"\s+", "", str(course.get("city") or ""))
    return not city or city in re.sub(r"\s+", "", address)
def camera_count(course):
    return len(course.get("webcams") or []) + len(course.get("roadCameras") or [])
def main():
    coords, results = {}, []
    courses = [c for c in DATA.get("courses", []) if camera_count(c) < 3]
    last_call = 0.0
    for index, course in enumerate(courses, 1):
        course_id = course.get("id")
        name = str(course.get("name") or "").strip()
        address = str(course.get("address") or "").strip()
        city = str(course.get("city") or "").strip()
        region = str(course.get("region") or "").strip()
        query = " ".join(x for x in (name, city, region) if x)
        try:
            delay = 0.35 - (time.monotonic() - last_call)
            if delay > 0:
                time.sleep(delay)
            payload = request_json(
                "https://dapi.kakao.com/v2/local/search/keyword.json?" +
                urllib.parse.urlencode({"query": query, "size": 15})
            )
            last_call = time.monotonic()
            target = normalize(name)
            matches = []
            for item in payload.get("documents", []):
                if "골프장" not in str(item.get("category_name") or ""):
                    continue
                place_name = normalize(item.get("place_name"))
                if not target or not (target == place_name or target in place_name or place_name in target):
                    continue
                found_address = str(item.get("road_address_name") or item.get("address_name") or "")
                if not region_matches(course, found_address) or not city_matches(course, found_address):
                    continue
                matches.append(item)
            if not matches and address:
                delay = 0.35 - (time.monotonic() - last_call)
                if delay > 0:
                    time.sleep(delay)
                p = request_json(
                    "https://dapi.kakao.com/v2/local/search/address.json?" +
                    urllib.parse.urlencode({"query": address, "size": 10})
                )
                last_call = time.monotonic()
                for item in p.get("documents", []):
                    found = item.get("road_address") or item.get("address") or {}
                    found_text = " ".join(str(found.get(k) or "") for k in (
                        "region_1depth_name", "region_2depth_name",
                        "region_3depth_name", "address_name"
                    ))
                    if region_matches(course, found_text) and city_matches(course, found_text):
                        matches.append({"x": item["x"], "y": item["y"]})
            if len(matches) == 1:
                coords[course_id] = {
                    "latitude": float(matches[0]["y"]),
                    "longitude": float(matches[0]["x"]),
                }
                results.append({"id": course_id, "status": "matched"})
            elif len(matches) > 1:
                results.append({"id": course_id, "status": "ambiguous"})
            else:
                results.append({"id": course_id, "status": "not-found"})
        except Exception as exc:
            results.append({"id": course_id, "status": "lookup-error", "errorType": type(exc).__name__})
        if index % 25 == 0:
            print("Progress: " + str(index) + "/" + str(len(courses)), flush=True)
    OUT.write_text(json.dumps(coords, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = {
        "eligible": len(courses),
        "matched": len(coords),
        "ambiguous": sum(x["status"] == "ambiguous" for x in results),
        "notFound": sum(x["status"] == "not-found" for x in results),
        "errors": sum(x["status"] == "lookup-error" for x in results),
    }
    REPORT.write_text(json.dumps({
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "results": results,
        "coordinateRetention": "Kakao coordinates are temporary workflow-run data and are not committed or included in artifacts.",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
if __name__ == "__main__":
    main()
