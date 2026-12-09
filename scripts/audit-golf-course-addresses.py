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
HEADERS = {"Authorization": "KakaoAK " + KEY, "User-Agent": "OutdoorCamera-GolfAddressAudit/5.0"}
last_request = 0.0
api_calls = 0

PROVINCE_ALIASES = {
    "경기도": ("경기",), "강원도": ("강원", "강원특별자치도"),
    "강원특별자치도": ("강원", "강원도"), "충청북도": ("충북",),
    "충청남도": ("충남",), "경상북도": ("경북",), "경상남도": ("경남",),
    "전라남도": ("전남",), "전북특별자치도": ("전북", "전라북도"),
    "전라북도": ("전북", "전북특별자치도"), "제주특별자치도": ("제주",),
    "부산광역시": ("부산",), "대구광역시": ("대구",), "인천광역시": ("인천",),
    "서울특별시": ("서울",), "광주광역시": ("광주",), "울산광역시": ("울산",),
    "세종특별자치시": ("세종",),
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

def province_matches(expected, address):
    if not expected or not address:
        return True
    candidates = (expected,) + PROVINCE_ALIASES.get(expected, ())
    return any(token in address for token in candidates)

def city_county(value):
    """Return the first si/gun/gu after the province/metro prefix."""
    value = str(value or "")
    province_tokens = {
        "서울특별시", "부산광역시", "대구광역시", "인천광역시",
        "광주광역시", "대전광역시", "울산광역시", "세종특별자치시",
        "경기도", "강원도", "강원특별자치도", "충청북도", "충청남도",
        "전라북도", "전북특별자치도", "전라남도", "경상북도",
        "경상남도", "제주특별자치도", "전남광주통합특별시",
        # Kakao road-address strings often abbreviate metro names (e.g. "대구 군위군").
        "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
    }
    matches = re.findall(r"[가-힣]+(?:시|군|구)", value)
    return next((item for item in matches if item not in province_tokens), "")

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
        audit_detail = {"courseId": course_id, "name": name, "storedRegion": region, "storedCity": city, "storedAddress": address}
        if not address:
            row_issues.append("MISSING_ADDRESS")
        if not city:
            row_issues.append("MISSING_CITY")
        try:
            docs = kakao_keyword(" ".join(x for x in (name, city, region) if x))
            target = normalize(name)
            matches = []
            for doc in docs:
                category = str(doc.get("category_name") or "")
                if "골프장" not in category:
                    continue
                place = normalize(doc.get("place_name"))
                if target and (target == place or target in place or place in target):
                    found_address = str(doc.get("road_address_name") or doc.get("address_name") or "")
                    if found_address:
                        matches.append((doc, found_address))
            # De-duplicate repeated API representations of the same named place/address.
            unique = {(normalize(doc.get("place_name")), found) for doc, found in matches}
            if not unique:
                row_issues.append("NO_VERIFIED_GOLF_PLACE_MATCH")
            elif len(unique) > 1:
                row_issues.append("AMBIGUOUS_GOLF_PLACE_MATCH")
            else:
                found = next(iter(unique))[1]
                audit_detail["kakaoAddress"] = found
                audit_detail["kakaoCityCounty"] = city_county(found)
                audit_detail["storedCityCounty"] = city_county(city)
                if region and not province_matches(region, found):
                    row_issues.append("STORED_REGION_DIFFERS_FROM_KAKAO_ADDRESS")
                expected_city = city_county(city)
                found_city = city_county(found)
                if expected_city and found_city and expected_city != found_city:
                    row_issues.append("STORED_CITY_COUNTY_DIFFERS_FROM_KAKAO_ADDRESS")
                elif expected_city and not found_city:
                    row_issues.append("KAKAO_ADDRESS_CITY_COUNTY_UNPARSEABLE")
        except Exception as exc:
            row_issues.append("LOOKUP_ERROR")
            print(f"Lookup error for {course_id}: {type(exc).__name__}", flush=True)
        if row_issues:
            issues.append({"courseId": course_id, "issues": row_issues})
            counts.update(row_issues)
            audit_detail["issues"] = row_issues
            print(json.dumps(audit_detail, ensure_ascii=False), flush=True)
        if index % 50 == 0:
            print(f"Audited {index}/{len(courses)} | API calls: {api_calls}", flush=True)
    print(json.dumps({
        "totalCourses": len(courses),
        "flaggedCount": len(issues),
        "apiCalls": api_calls,
        "issueCounts": dict(counts),
        "comparisonPolicy": "Province alias + si/gun/gu only; eup/myeon/dong and road-name differences are not treated as city mismatches.",
        "coordinatePolicy": "No golf-course coordinates are read, generated, stored, or reported."
    }, ensure_ascii=False))

if __name__ == "__main__":
    main()
