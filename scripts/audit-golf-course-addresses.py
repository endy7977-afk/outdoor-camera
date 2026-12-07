import json, os, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

KEY=os.environ.get("KAKAO_REST_API_KEY","").strip()
if not KEY: raise SystemExit("Missing KAKAO_REST_API_KEY")
DATA=json.loads(Path("data/golf-courses.json").read_text(encoding="utf-8"))
courses=DATA.get("courses",[])
headers={"Authorization":"KakaoAK "+KEY,"User-Agent":"OutdoorCamera-GolfAudit/1.0"}
last=0.0
def api(path, params):
    global last
    wait=.13-(time.monotonic()-last)
    if wait>0: time.sleep(wait)
    url="https://dapi.kakao.com/v2/local/"+path+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req,timeout=25) as r: data=json.loads(r.read().decode())
    last=time.monotonic()
    return data.get("documents",[])
def norm(s):
    return "".join(ch.lower() for ch in str(s or "") if ch.isalnum())
def region_group(s):
    s=str(s or "")
    for k,v in [("서울","서울특별시"),("부산","부산광역시"),("대구","대구광역시"),("인천","인천광역시"),("광주","광주광역시"),("대전","대전광역시"),("울산","울산광역시"),("세종","세종특별자치시"),("경기","경기도"),("강원","강원특별자치도"),("충북","충청북도"),("충남","충청남도"),("전북","전북특별자치도"),("전라북도","전북특별자치도"),("전남","전라남도"),("경북","경상북도"),("경남","경상남도"),("제주","제주특별자치도")]:
        if s.startswith(k): return v
    return None
issues=[]
for i,c in enumerate(courses,1):
    name=c.get("name","").strip()
    addr=c.get("address","").strip()
    city=c.get("city","").strip()
    coords=c.get("coordinates") or {}
    lat,lon=coords.get("latitude"),coords.get("longitude")
    rec={"id":c.get("id"),"name":name,"regionStored":c.get("region"),"cityStored":city,"addressStored":addr,"coordinatesStored":coords}
    try:
        # Officially registered place result; exact/near-exact name match only.
        docs=api("search/keyword.json",{"query":name,"size":15})
        matches=[]
        target=norm(name.replace("컨트리클럽","CC").replace("골프클럽","CC"))
        for d in docs:
            pn=norm(d.get("place_name",""))
            if target and (target in pn or pn in target):
                matches.append(d)
        # Prefer result geographically close to stored point when there are duplicates.
        if lat is not None and lon is not None and matches:
            matches.sort(key=lambda d:(float(d.get("y",0))-float(lat))**2+(float(d.get("x",0))-float(lon))**2)
        chosen=matches[0] if matches else None
        if chosen:
            road=chosen.get("road_address") or {}
            ad=chosen.get("address") or {}
            official=road.get("address_name") or ad.get("address_name") or ""
            place={"placeName":chosen.get("place_name"),"address":official,"category":chosen.get("category_name"),"phone":chosen.get("phone"),"latitude":float(chosen["y"]),"longitude":float(chosen["x"])}
            rec["kakaoPlace"]=place
            # Region/city consistency based on Kakao's matched place address.
            expected=region_group(official)
            stored=region_group(addr) or region_group(city)
            if expected and stored and expected!=stored:
                rec["issues"]=["ADDRESS_REGION_MISMATCH"]
            elif expected and c.get("region") and expected!=c.get("region"):
                rec["issues"]=["CATEGORY_REGION_MISMATCH"]
            else: rec["issues"]=[]
            if lat is not None and lon is not None:
                # Approximate distance in km.
                import math
                dy=(float(lat)-place["latitude"])*111
                dx=(float(lon)-place["longitude"])*111*math.cos(math.radians(float(lat)))
                rec["coordinateDistanceKm"]=round(math.hypot(dx,dy),3)
                if rec["coordinateDistanceKm"]>2:
                    rec.setdefault("issues",[]).append("COORDINATE_MISMATCH_OVER_2KM")
            if official and addr and norm(official)[:12] not in norm(addr) and norm(addr)[:12] not in norm(official):
                rec.setdefault("issues",[]).append("ADDRESS_TEXT_DIFFERS")
        else:
            rec["issues"]=["NO_EXACT_KAKAO_PLACE_MATCH"]
            # Reverse-geocode coordinates to independently check administrative region.
            if lat is not None and lon is not None:
                rev=api("geo/coord2regioncode.json",{"x":lon,"y":lat})
                if rev:
                    rec["coordinateRegion"]={"sido":rev[0].get("region_1depth_name"),"sigungu":rev[0].get("region_2depth_name"),"dong":rev[0].get("region_3depth_name")}
        if not addr: rec.setdefault("issues",[]).append("MISSING_ADDRESS")
        if not city: rec.setdefault("issues",[]).append("MISSING_CITY")
        if rec.get("issues"): issues.append(rec)
    except Exception as e:
        rec["issues"]=["API_OR_LOOKUP_ERROR"]
        rec["error"]=str(e)[:500]
        issues.append(rec)
    if i%50==0: print(f"Audited {i}/{len(courses)}",flush=True)

report={"generatedAt":datetime.now(timezone.utc).isoformat(),"provider":"Kakao Local keyword search + coordinate reverse geocoding","totalCourses":len(courses),"flaggedCount":len(issues),"flagged":issues}
Path("golf-course-address-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
from collections import Counter
counts=Counter(x for r in issues for x in r.get("issues",[]))
print(json.dumps({"total":len(courses),"flagged":len(issues),"issueTypes":counts},ensure_ascii=False))
