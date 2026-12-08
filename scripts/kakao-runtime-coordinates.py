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
if not KEY:
    raise SystemExit("Missing KAKAO_REST_API_KEY")

ALIASES = {
    "경기도": ("경기",), "강원도": ("강원", "강원특별자치도"),
    "강원특별자치도": ("강원", "강원도"), "충청북도": ("충북",),
    "충청남도": ("충남",), "경상북도": ("경북",), "경상남도": ("경남",),
    "전라남도": ("전남",), "전북특별자치도": ("전북", "전라북도"),
    "제주특별자치도": ("제주",), "부산광역시": ("부산",),
    "대구광역시": ("대구",), "인천광역시": ("인천",),
}
def norm(v):
    v = str(v or "").lower()
    v = re.sub(r"(골프앤리조트|골프&리조트|골프장|컨트리클럽|골프클럽|countryclub|golfclub|cc|gc)", "", v)
    return re.sub(r"[^0-9a-z가-힣]", "", v)
def api(query):
    url = "https://dapi.kakao.com/v2/local/search/keyword.json?" + urllib.parse.urlencode({"query": query, "size": 15})
    req = urllib.request.Request(url, headers={"Authorization": "KakaoAK " + KEY, "User-Agent": "OutdoorCamera/1.0"})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.loads(res.read().decode("utf-8")).get("documents", [])
coords = {}
rows = []
last = 0.0
for i, course in enumerate(DATA.get("courses", []), 1):
    name = str(course.get("name") or "").strip()
    query = " ".join(x for x in (name, course.get("city")) if x)
    try:
        delay = 0.15 - (time.monotonic() - last)
        if delay > 0: time.sleep(delay)
        docs = api(query)
        last = time.monotonic()
        target = norm(name)
        matches = []
        for d in docs:
            if "골프장" not in str(d.get("category_name", "")): continue
            pn = norm(d.get("place_name"))
            if not target or not (target == pn or target in pn or pn in target): continue
            addr = (d.get("road_address_name") or d.get("address_name") or "")
            region = str(course.get("region") or "")
            aliases = ALIASES.get(region, ())
            if region and not (region in addr or any(a in addr for a in aliases)): continue
            city = str(course.get("city") or "").replace(" ", "")
            if city and city not in addr.replace(" ", ""): continue
            matches.append(d)
        if len(matches) == 1:
            coords[course["id"]] = {"latitude": float(matches[0]["y"]), "longitude": float(matches[0]["x"])}
            rows.append({"id": course["id"], "status": "matched"})
        elif len(matches) > 1:
            rows.append({"id": course["id"], "status": "ambiguous"})
        else:
            rows.append({"id": course["id"], "status": "not-found"})
    except Exception:
        rows.append({"id": course["id"], "status": "lookup-error"})
    if i % 25 == 0: print(f"Progress: {i}/{len(DATA.get('courses', []))}", flush=True)
OUT.write_text(json.dumps(coords, ensure_ascii=False) + "\n", encoding="utf-8")
summary = {"total": len(rows), "matched": len(coords), "ambiguous": sum(x["status"]=="ambiguous" for x in rows), "notFound": sum(x["status"]=="not-found" for x in rows), "errors": sum(x["status"]=="lookup-error" for x in rows)}
Path("golf-course-kakao-runtime-report.json").write_text(json.dumps({"generatedAt": datetime.now(timezone.utc).isoformat(), "summary": summary, "results": rows}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False))
