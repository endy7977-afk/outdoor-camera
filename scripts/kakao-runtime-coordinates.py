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
    "전라북도": ("전북", "전북특별자치도"), "제주특별자치도": ("제주",),
    "부산광역시": ("부산",), "대구광역시": ("대구",),
    "인천광역시": ("인천",), "서울특별시": ("서울",),
    "광주광역시": ("광주",), "울산광역시": ("울산",),
}

def request_json(url):
    req = urllib.request.Request(url, headers={
        "Authorization": "KakaoAK " + KEY,
        "User-Agent": "OutdoorCamera-CCTV-Selector/2.0",
    })
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))

def normalize(value):
    return re.sub(r"\\s+", "", str(value or ""))

def region_matches(course, address):
    region = str(course.get("region") or "").strip()
    if not region:
        return True
    aliases = REGION_ALIASES.get(region, ())
    return region in address or any(alias in address for alias in aliases)

def city_token(value):
    match = re.search(r"([가-힣]+(?:시|군|구))", str(value or ""))
    return match.group(1) if match else ""

def city_matches(course, address):
    expected = city_token(course.get("city"))
    return not expected or expected in address

def camera_count(course):
    return len(course.get("webcams") or []) + len(course.get("roadCameras") or [])

def main():
    coords, results = {}, []
    courses = [c for c in DATA.get("courses", []) if camera_count(c) < 3]
    last_call = 0.0

    for index, course in enumerate(courses, 1):
        course_id = course.get("id")
        address = str(course.get("address") or "").strip()
        region = str(course.get("region") or "").strip()
        city = str(course.get("city") or "").strip()

        # Kakao is used only to geocode the already-recorded address.
        # Course-name keyword search is intentionally not used for address verification.
        if not address:
            results.append({"id": course_id, "status": "missing-address"})
            continue

        try:
            delay = 0.35 - (time.monotonic() - last_call)
            if delay > 0:
                time.sleep(delay)

            payload = request_json(
                "https://dapi.kakao.com/v2/local/search/address.json?" +
                urllib.parse.urlencode({"query": address, "size": 10})
            )
            last_call = time.monotonic()

            matches = {}
            for item in payload.get("documents", []):
                road = item.get("road_address") or {}
                parcel = item.get("address") or {}
                found_text = " ".join(str(x or "") for x in (
                    road.get("region_1depth_name"), road.get("region_2depth_name"),
                    road.get("region_3depth_name"), road.get("address_name"),
                    parcel.get("region_1depth_name"), parcel.get("region_2depth_name"),
                    parcel.get("region_3depth_name"), parcel.get("address_name"),
                ))
                if not region_matches(course, found_text) or not city_matches(course, found_text):
                    continue
                try:
                    point = (float(item["x"]), float(item["y"]))
                except (KeyError, TypeError, ValueError):
                    continue
                matches[point] = found_text

            if len(matches) == 1:
                (longitude, latitude), _ = next(iter(matches.items()))
                coords[course_id] = {"latitude": latitude, "longitude": longitude}
                results.append({"id": course_id, "status": "matched"})
            elif len(matches) > 1:
                results.append({"id": course_id, "status": "ambiguous"})
            else:
                results.append({"id": course_id, "status": "not-found"})
        except Exception as exc:
            results.append({
                "id": course_id,
                "status": "lookup-error",
                "errorType": type(exc).__name__,
            })

        if index % 25 == 0:
            print("Progress: " + str(index) + "/" + str(len(courses)), flush=True)

    OUT.write_text(json.dumps(coords, ensure_ascii=False) + "\\n", encoding="utf-8")
    summary = {
        "eligible": len(courses),
        "matched": len(coords),
        "ambiguous": sum(x["status"] == "ambiguous" for x in results),
        "notFound": sum(x["status"] in ("not-found", "missing-address") for x in results),
        "errors": sum(x["status"] == "lookup-error" for x in results),
    }
    REPORT.write_text(json.dumps({
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "results": results,
        "coordinateRetention": "Kakao coordinates are temporary workflow-run data and are not committed or included in artifacts.",
        "geocodingPolicy": "Address API only. No Kakao keyword search or golf-course name matching is used.",
    }, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))

if __name__ == "__main__":
    main()
