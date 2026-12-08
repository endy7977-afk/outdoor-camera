import json
import os
import re
import time
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

DATA_PATH = Path("data/golf-courses.json")
REPORT_PATH = Path("golf-course-address-enrichment-report.json")
DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
COURSES = DATA.get("courses", [])

NAVER_ID = os.getenv("NAVER_API_HUB_CLIENT_ID", "").strip()
NAVER_SECRET = os.getenv("NAVER_API_HUB_CLIENT_SECRET", "").strip()
KAKAO_KEY = os.getenv("KAKAO_REST_API_KEY", "").strip()
SGIS_KEY = os.getenv("SGIS_CONSUMER_KEY", "").strip()
SGIS_SECRET = os.getenv("SGIS_CONSUMER_SECRET", "").strip()
SGIS_APPROVED = os.getenv("SGIS_COMMERCIAL_USE_APPROVED", "").lower() == "true"

REGION_ALIASES = {
    "경기도": ("경기",), "강원도": ("강원", "강원특별자치도"),
    "강원특별자치도": ("강원", "강원도"), "충청북도": ("충북",),
    "충청남도": ("충남",), "경상북도": ("경북",), "경상남도": ("경남",),
    "전라남도": ("전남",), "전북특별자치도": ("전북", "전라북도"),
    "제주특별자치도": ("제주",), "부산광역시": ("부산",),
    "대구광역시": ("대구",), "인천광역시": ("인천",),
}
BLOCKED_HOSTS = (
    "naver.com", "kakao.com", "daum.net", "google.", "tmap.co.kr",
    "youtube.com", "instagram.com", "facebook.com", "blogspot.",
)
last_call = 0.0


def request_json(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "OutdoorCamera/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_html(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None, None
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(robots_url)
        rp.read()
        if not rp.can_fetch("OutdoorCameraAddressBot/1.0", url):
            return None, None
    except Exception:
        # Fail closed when robots.txt cannot be checked.
        return None, None
    req = urllib.request.Request(url, headers={"User-Agent": "OutdoorCameraAddressBot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            if "text/html" not in response.headers.get("Content-Type", "").lower():
                return None, None
            raw = response.read(2_000_000).decode("utf-8", errors="replace")
            return raw, response.geturl()
    except Exception:
        return None, None


class JsonLdParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_jsonld = False
        self.parts = []
        self.blocks = []
    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
            self.in_jsonld = True
            self.parts = []
    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.in_jsonld:
            self.blocks.append("".join(self.parts))
            self.in_jsonld = False
    def handle_data(self, data):
        if self.in_jsonld:
            self.parts.append(data)


def flatten(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from flatten(child)
    elif isinstance(value, list):
        for child in value:
            yield from flatten(child)


def extract_official_address(html):
    parser = JsonLdParser()
    parser.feed(html)
    for block in parser.blocks:
        try:
            data = json.loads(block)
        except Exception:
            continue
        for item in flatten(data):
            addr = item.get("address")
            if isinstance(addr, dict):
                parts = [
                    addr.get("addressRegion"), addr.get("addressLocality"),
                    addr.get("streetAddress"), addr.get("postOfficeBoxNumber")
                ]
                value = " ".join(str(p).strip() for p in parts if p and str(p).strip())
                if len(value) >= 8 and any(x in value for x in ("도", "시", "군")):
                    return value
            elif isinstance(addr, str) and len(addr) >= 8:
                return addr
    return None


def naver_links(course):
    global last_call
    query = " ".join(x for x in [course.get("name", ""), course.get("city", ""), "골프장 공식 홈페이지 주소"] if x)
    params = urllib.parse.urlencode({"query": query, "display": 10, "start": 1, "format": "json"})
    url = "https://naverapihub.apigw.ntruss.com/search/v1/webkr?" + params
    headers = {
        "X-NCP-APIGW-API-KEY-ID": NAVER_ID,
        "X-NCP-APIGW-API-KEY": NAVER_SECRET,
        "User-Agent": "OutdoorCamera/1.0",
    }
    wait = 0.15 - (time.monotonic() - last_call)
    if wait > 0:
        time.sleep(wait)
    payload = request_json(url, headers)
    last_call = time.monotonic()
    # Search result fields are transient only. Never write them to the repository/report.
    links = []
    for item in payload.get("items", []):
        link = item.get("link", "")
        host = urlparse(link).hostname or ""
        if host and not any(b in host.lower() for b in BLOCKED_HOSTS):
            links.append(link)
    return links


def region_ok(course, address):
    region = str(course.get("region", "")).strip()
    if not region or not address:
        return False
    aliases = REGION_ALIASES.get(region, ())
    return region in address or any(a in address for a in aliases)


def city_ok(course, address):
    city = str(course.get("city", "")).strip()
    if not city:
        return True
    city = re.sub(r"\s+", "", city)
    return city in re.sub(r"\s+", "", address)


def sgis_token():
    url = "https://sgisapi.mods.go.kr/OpenAPI3/auth/authentication.json"
    payload = request_json(url + "?" + urllib.parse.urlencode({
        "consumer_key": SGIS_KEY, "consumer_secret": SGIS_SECRET
    }))
    if payload.get("errCd") != 0:
        raise RuntimeError("SGIS_AUTH_FAILED")
    return payload["result"]["accessToken"]


def sgis_geocode(token, address):
    url = "https://sgisapi.mods.go.kr/OpenAPI3/addr/geocode.json"
    payload = request_json(url + "?" + urllib.parse.urlencode({
        "accessToken": token, "address": address, "pagenum": 0, "resultcount": 10
    }))
    if payload.get("errCd") != 0:
        raise RuntimeError("SGIS_GEOCODE_FAILED")
    result = payload.get("result", {})
    rows = result.get("resultdata", [])
    if result.get("matching") != "1":
        return None
    # Prefer a building-level match; do not accept administrative-area centroids.
    rows = [r for r in rows if str(r.get("addr_type")) == "6"]
    if len(rows) != 1:
        return None
    row = rows[0]
    return float(row["X"]), float(row["Y"])


def kakao_place(course):
    if not KAKAO_KEY:
        return None
    query = urllib.parse.urlencode({"query": course.get("name", ""), "size": 15})
    payload = request_json(
        "https://dapi.kakao.com/v2/local/search/keyword.json?" + query,
        {"Authorization": "KakaoAK " + KAKAO_KEY, "User-Agent": "OutdoorCamera/1.0"},
    )
    target = re.sub(r"[^0-9a-z가-힣]", "", str(course.get("name", "")).lower())
    for item in payload.get("documents", []):
        if "골프장" not in str(item.get("category_name", "")):
            continue
        name = re.sub(r"[^0-9a-z가-힣]", "", str(item.get("place_name", "")).lower())
        if target and (target in name or name in target):
            # Coordinates remain in memory only; never serialize Kakao response values.
            return float(item["y"]), float(item["x"])
    return None


def main():
    report = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "NAVER API HUB discovery; official-site address extraction; SGIS geocoding; Kakao live cross-check",
        "summary": {},
        "results": [],
        "blockedReasons": [],
    }
    if not (NAVER_ID and NAVER_SECRET):
        report["blockedReasons"].append("MISSING_NAVER_API_HUB_CREDENTIALS")
    if not (SGIS_KEY and SGIS_SECRET):
        report["blockedReasons"].append("MISSING_SGIS_CREDENTIALS")
    if not SGIS_APPROVED:
        report["blockedReasons"].append("SGIS_COMMERCIAL_USE_APPROVAL_NOT_CONFIRMED")
    if report["blockedReasons"]:
        report["summary"] = {"processed": 0, "addressUpdated": 0, "coordinatesAdded": 0, "blocked": len(COURSES)}
        REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report["summary"], ensure_ascii=False))
        print("Blocked: " + ",".join(report["blockedReasons"]))
        return

    # Import only after approval is confirmed; coordinates returned by SGIS are
    # converted from UTM-K (EPSG:5179) to WGS84 for the site's data format.
    from pyproj import Transformer
    transformer = Transformer.from_crs("EPSG:5179", "EPSG:4326", always_xy=True)
    token = sgis_token()
    address_updated = 0
    coordinates_added = 0

    for index, course in enumerate(COURSES, 1):
        row = {"id": course.get("id"), "status": "unchanged", "issues": []}
        current_address = str(course.get("address", "")).strip()
        address = None
        official_source = None

        # Only missing coordinates or incomplete addresses need discovery.
        needs_lookup = (
            not current_address or not course.get("coordinates")
            or not course.get("coordinates", {}).get("latitude")
            or not course.get("coordinates", {}).get("longitude")
        )
        if needs_lookup:
            candidate_urls = []
            if course.get("officialUrl"):
                candidate_urls.append(course["officialUrl"])
            candidate_urls.extend(naver_links(course))
            seen = set()
            for url in candidate_urls:
                host = (urlparse(url).hostname or "").lower()
                if not host or host in seen:
                    continue
                seen.add(host)
                html, canonical = fetch_html(url)
                if not html:
                    continue
                extracted = extract_official_address(html)
                if extracted and region_ok(course, extracted) and city_ok(course, extracted):
                    address = extracted
                    official_source = canonical or url
                    break

        if address:
            if address != current_address:
                course["address"] = address
                address_updated += 1
            course["addressSource"] = official_source
            row["addressStatus"] = "official-site-address"
        elif not current_address:
            row["issues"].append("NO_VERIFIABLE_OFFICIAL_ADDRESS")

        final_address = address or current_address
        if final_address and (not course.get("coordinates") or not course.get("coordinates", {}).get("latitude")):
            try:
                utm = sgis_geocode(token, final_address)
                if not utm:
                    row["issues"].append("NO_UNAMBIGUOUS_BUILDING_LEVEL_GEOCODE")
                else:
                    kakao = kakao_place(course)
                    lon, lat = transformer.transform(utm[0], utm[1])
                    if kakao:
                        dy = (lat - kakao[0]) * 111.0
                        dx = (lon - kakao[1]) * 111.0
                        if (dx * dx + dy * dy) ** 0.5 > 2.0:
                            row["issues"].append("SGIS_KAKAO_COORDINATE_MISMATCH")
                        else:
                            course["coordinates"] = {"latitude": round(lat, 7), "longitude": round(lon, 7)}
                            course["coordinatesSource"] = "SGIS OpenAPI geocoding (EPSG:5179 to WGS84)"
                            course["coordinatesQuality"] = "building-level-match; Kakao live cross-check"
                            coordinates_added += 1
                            row["coordinateStatus"] = "geocoded-and-live-cross-checked"
                    else:
                        row["issues"].append("KAKAO_LIVE_CROSSCHECK_UNAVAILABLE")
            except Exception:
                row["issues"].append("GEOCODING_REQUEST_FAILED")

        if row["issues"]:
            row["status"] = "review-required"
        elif row.get("coordinateStatus") or row.get("addressStatus"):
            row["status"] = "updated"
        report["results"].append(row)
        if index % 25 == 0:
            print(f"Progress: {index}/{len(COURSES)}", flush=True)
        time.sleep(0.12)

    DATA["updatedAt"] = datetime.now(timezone.utc).date().isoformat()
    DATA_PATH.write_text(json.dumps(DATA, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["summary"] = {
        "processed": len(COURSES), "addressUpdated": address_updated,
        "coordinatesAdded": coordinates_added,
        "reviewRequired": sum(1 for r in report["results"] if r["status"] == "review-required"),
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
