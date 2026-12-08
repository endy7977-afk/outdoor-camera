import json
import os
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

KEY = os.environ.get("KAKAO_REST_API_KEY", "").strip()
if not KEY:
    raise SystemExit("Missing KAKAO_REST_API_KEY")

courses = json.loads(Path("data/golf-courses.json").read_text(encoding="utf-8")).get("courses", [])
HEADERS = {"Authorization": "KakaoAK " + KEY, "User-Agent": "OutdoorCamera-GolfAddressAudit/4.0"}
last_request = 0.0
api_calls = 0

REGION_ALIASES = {
    "경기도": ("경기",), "강원도": ("강원", "강원특별자치도"),
    "강원특별자치도": ("강원", "강원도"), "충청북도": ("충북",),
    "충청남도": ("충남",), "경상북도": ("경북",), "경상남도": ("경남",),
    "전라남도": ("전남",), "전북특별자치도": ("전북", "전라북도"),
    "제주특별자치도": ("제주",), "부산광역시": ("부산",),
    "대구광역시": ("대구",), "인천광역시": ("인천",),
    "서울특별시": ("서울",), "광주광역시": ("광주",),
    "울산광역시": ("울산",),
}

def kakao_keyword(query):
    global last_request, api_calls
    wait = 0.15 - (time.monotonic() - last_request)
    if wait > 0:
        time.sleep(wait)
    url = "https://dapi.kakao.com/v2/local/search/keyword.json?" + urllib.parse.urlencode({"query": query, "size": 15})
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    last_request = time.monotonic()
    api_calls += 1
    return payload.get("documents", [])

def normalize(value):
    value = str(value or "").lower()
    value = re.sub(r"(골프앤리조트|골프&리조트|골프장|컨트리클럽|골프클럽|countryclub|golfclub|cc|gc)", "", value)
    return re.sub(r"[^0-9a-z가-힣]", "", value)

def region_matches(expected, address):
    if not expected or not address:
        return True
    return expected in address or any(alias in address for alias in REGION_ALIASES.get(expected, ()))

def main():
    issues = []
    counts = Counter()
    for index, course in enumerate(courses, 1):
        course_id = course.get("id")
        name = str(course.get("name") or "").strip()
        address = str(course.get("address") or "").strip()
        city = str(course.get("city") or "").strip()
        region = str(course.get("region") or "").strip()
        row_issues = []
        if not address:
            row_issues.append("MISSING_ADDRESS")
        if not city:
            row_issues.append("MISSING_CITY")
        try:
            docs = kakao_keyword(" ".join(x for x in (name, city, region) if x))
            target = normalize(name)
            matches = []
            for doc in docs:
                if "골프장" not in str(doc.get("category_name") or ""):
                    continue
                place = normalize(doc.get("place_name"))
                if target and (target == place or target in place or place in target):
                    found_address = str(doc.get("road_address_name") or doc.get("address_name") or "")
                    if found_address:
                        matches.append((doc, found_address))
            if not matches:
                row_issues.append("NO_VERIFIED_GOLF_PLACE_MATCH")
            else:
                # A uniquely matched place is required before checking its address.
                unique = {(normalize(doc.get("place_name")), found) for doc, found in matches}
                if len(unique) > 1:
                    row_issues.append("AMBIGUOUS_GOLF_PLACE_MATCH")
                else:
                    found = matches[0][1]
                    if region and not region_matches(region, found):
                        row_issues.append("STORED_REGION_DIFFERS_FROM_KAKAO_ADDRESS")
                    compact_city = re.sub(r"\\s+", "", city)
                    compact_found = re.sub(r"\\s+", "", found)
                    if city and compact_city not in compact_found:
                        row_issues.append("STORED_CITY_DIFFERS_FROM_KAKAO_ADDRESS")
        except Exception:
            row_issues.append("LOOKUP_ERROR")
        if row_issues:
            issues.append({"courseId": course_id, "issues": row_issues})
            counts.update(row_issues)
            print(json.dumps({"courseId": course_id, "issues": row_issues}, ensure_ascii=False), flush=True)
        if index % 50 == 0:
            print(f"Audited {index}/{len(courses)} | API calls: {api_calls}", flush=True)
    print(json.dumps({
        "totalCourses": len(courses),
        "flaggedCount": len(issues),
        "apiCalls": api_calls,
        "issueCounts": dict(counts),
        "coordinatePolicy": "No golf-course coordinates are read, generated, stored, or reported."
    }, ensure_ascii=False))

if __name__ == "__main__":
    main()
