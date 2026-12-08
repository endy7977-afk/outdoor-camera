import json
import math
import os
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

KEY = os.environ.get("KAKAO_REST_API_KEY", "").strip()
if not KEY:
    raise SystemExit("Missing KAKAO_REST_API_KEY")

DATA = json.loads(Path("data/golf-courses.json").read_text(encoding="utf-8"))
courses = DATA.get("courses", [])
HEADERS = {
    "Authorization": "KakaoAK " + KEY,
    "User-Agent": "OutdoorCamera-GolfAudit/3.0",
}
last_request = 0.0
api_calls = 0


def api(path, params):
    global last_request, api_calls
    wait = 0.14 - (time.monotonic() - last_request)
    if wait > 0:
        time.sleep(wait)
    url = "https://dapi.kakao.com/v2/local/" + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    last_request = time.monotonic()
    api_calls += 1
    return payload.get("documents", [])


def norm(value):
    value = str(value or "").lower()
    value = re.sub(r"(골프앤리조트|골프&리조트|골프장|컨트리클럽|골프클럽|countryclub|golfclub|cc|gc)", "", value)
    return re.sub(r"[^0-9a-z가-힣]", "", value)


def km(a, b):
    dy = (float(a["latitude"]) - float(b["latitude"])) * 111
    dx = (float(a["longitude"]) - float(b["longitude"])) * 111 * math.cos(math.radians(float(a["latitude"])))
    return round(math.hypot(dx, dy), 3)


REGION_NAMES = {
    "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시",
    "인천": "인천광역시", "광주": "광주광역시", "대전": "대전광역시",
    "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도",
    "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도",
    "전북": "전북특별자치도", "전남": "전라남도", "경북": "경상북도",
    "경남": "경상남도", "제주": "제주특별자치도",
    "강원도": "강원특별자치도", "전라북도": "전북특별자치도",
}


def region_name(address_text):
    text = str(address_text or "").strip()
    if not text:
        return ""
    first = text.split()[0].rstrip(",")
    return REGION_NAMES.get(first, first)


def address_from_doc(doc):
    road = doc.get("road_address_name", "") or ""
    parcel = doc.get("address_name", "") or ""
    source = road or parcel
    region = region_name(source)
    parts = source.split()
    return {
        "roadAddress": road,
        "parcelAddress": parcel,
        "sido": region,
        "sigungu": parts[1] if len(parts) > 1 else "",
        "eupmyeondong": parts[2] if len(parts) > 2 else "",
    }


def coord_address(lon, lat):
    # coord2address already includes both road/parcel address and administrative region.
    # A second coord2regioncode request is redundant for this audit.
    docs = api("geo/coord2address.json", {"x": lon, "y": lat})
    if not docs:
        return {}
    doc = docs[0]
    road = doc.get("road_address") or {}
    parcel = doc.get("address") or {}
    return {
        "roadAddress": road.get("address_name", ""),
        "parcelAddress": parcel.get("address_name", ""),
        "sido": road.get("region_1depth_name") or parcel.get("region_1depth_name", ""),
        "sigungu": road.get("region_2depth_name") or parcel.get("region_2depth_name", ""),
        "eupmyeondong": road.get("region_3depth_name") or parcel.get("region_3depth_name", ""),
    }


def region_matches(expected, stored_text):
    if not expected or not stored_text:
        return True
    aliases = {
        "강원특별자치도": ["강원", "강원도"],
        "전북특별자치도": ["전북", "전라북도"],
        "전남광주통합특별시": ["전남", "전라남도", "광주"],
        "경상북도": ["경북"], "경상남도": ["경남"],
        "충청북도": ["충북"], "충청남도": ["충남"],
        "전라남도": ["전남"], "경기도": ["경기"],
        "제주특별자치도": ["제주"],
    }
    accepted = aliases.get(expected, [expected.replace("특별자치", "")])
    return expected in stored_text or any(alias in stored_text for alias in accepted)


def main():
    report_rows = []
    for index, course in enumerate(courses, 1):
        name = str(course.get("name", "")).strip()
        stored = course.get("coordinates") or {}
        lat, lon = stored.get("latitude"), stored.get("longitude")
        rec = {
            "id": course.get("id"),
            "name": name,
            "issues": [],
        }
        try:
            # Kakao responses are used only in memory for this live audit.
            docs = api("search/keyword.json", {"query": name, "size": 15})
            target = norm(name)
            candidates = []
            for doc in docs:
                category = doc.get("category_name", "")
                if "골프장" not in category:
                    continue
                place_name = norm(doc.get("place_name", ""))
                score = SequenceMatcher(None, target, place_name).ratio() if target and place_name else 0
                if not target or not (target == place_name or target in place_name or place_name in target or score >= 0.76):
                    continue
                candidate = {
                    "latitude": float(doc["y"]),
                    "longitude": float(doc["x"]),
                    "score": round(score, 3),
                    "roadAddress": doc.get("road_address_name", ""),
                    "parcelAddress": doc.get("address_name", ""),
                }
                if lat is not None and lon is not None:
                    candidate["distanceFromStoredKm"] = km(
                        {"latitude": lat, "longitude": lon}, candidate
                    )
                candidates.append(candidate)

            candidates.sort(key=lambda item: (
                item.get("distanceFromStoredKm", 9999), -item["score"]
            ))

            if candidates:
                best = candidates[0]
                expected_place_region = address_from_doc({
                    "road_address_name": best.get("roadAddress", ""),
                    "address_name": best.get("parcelAddress", ""),
                }).get("sido", "")
                if len(candidates) > 1:
                    first_distance = candidates[0].get("distanceFromStoredKm", 9999)
                    second_distance = candidates[1].get("distanceFromStoredKm", 9999)
                    if (
                        candidates[0]["score"] == candidates[1]["score"]
                        and abs(first_distance - second_distance) < 1
                    ):
                        rec["issues"].append("AMBIGUOUS_GOLF_PLACE_MATCH")
                if lat is not None and lon is not None:
                    coordinate_distance = best.get("distanceFromStoredKm")
                    if coordinate_distance > 2:
                        rec["issues"].append("COURSE_COORDINATE_DIFFERS_FROM_MATCHED_PLACE")
                stored_region = str(course.get("region", ""))
                if (
                    expected_place_region and stored_region
                    and not region_matches(expected_place_region, stored_region)
                ):
                    rec["issues"].append("STORED_REGION_DIFFERS_FROM_MATCHED_GOLF_PLACE")
            else:
                rec["issues"].append("NO_VERIFIED_GOLF_CATEGORY_MATCH")

            if lat is not None and lon is not None:
                ca = coord_address(lon, lat)
                expected = ca.get("sido", "")
                stored_text = (str(course.get("address", "")) + " " + str(course.get("city", ""))).strip()
                if expected and stored_text and not region_matches(expected, stored_text):
                    rec["issues"].append("STORED_ADDRESS_DOES_NOT_MATCH_COORDINATE_REGION")
                if not course.get("address"):
                    rec["issues"].append("MISSING_ADDRESS")
                if not course.get("city"):
                    rec["issues"].append("MISSING_CITY")
            else:
                rec["issues"].append("MISSING_COORDINATES")

            if lat is not None and lon is not None and candidates:
                if candidates[0].get("distanceFromStoredKm", 0) > 2:
                    rec["issues"].append("REQUIRES_MANUAL_COORDINATE_REVIEW")

        except Exception as error:
            rec["issues"].append("LOOKUP_ERROR")

        if rec["issues"]:
            report_rows.append(rec)
        if index % 50 == 0:
            print(f"Audited {index}/{len(courses)} | API calls: {api_calls}", flush=True)

    report = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "Kakao Local API (live verification; response content not retained)",
        "totalCourses": len(courses),
        "flaggedCount": len(report_rows),
        "apiCalls": api_calls,
        "issueCounts": Counter(issue for row in report_rows for issue in row["issues"]),
        "flagged": report_rows,
    }
    Path("golf-course-address-audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    counts = Counter(issue for row in report_rows for issue in row["issues"])
    print(json.dumps({
        "total": len(courses),
        "flagged": len(report_rows),
        "apiCalls": api_calls,
        "issueTypes": counts,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
