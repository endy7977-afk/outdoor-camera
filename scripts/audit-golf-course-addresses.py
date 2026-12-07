import json, os, re, time, urllib.parse, urllib.request, math
from difflib import SequenceMatcher
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter

KEY=os.environ.get("KAKAO_REST_API_KEY","").strip()
if not KEY: raise SystemExit("Missing KAKAO_REST_API_KEY")
DATA=json.loads(Path("data/golf-courses.json").read_text(encoding="utf-8"))
courses=DATA.get("courses",[])
HEADERS={"Authorization":"KakaoAK "+KEY,"User-Agent":"OutdoorCamera-GolfAudit/2.0"}
last=0.0

def api(path, params):
    global last
    wait=.14-(time.monotonic()-last)
    if wait>0: time.sleep(wait)
    url="https://dapi.kakao.com/v2/local/"+path+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers=HEADERS)
    with urllib.request.urlopen(req,timeout=25) as r: data=json.loads(r.read().decode())
    last=time.monotonic()
    return data.get("documents",[])

def norm(s):
    s=str(s or "").lower()
    s=re.sub(r"(골프앤리조트|골프&리조트|골프장|컨트리클럽|골프클럽|countryclub|golfclub|cc|gc)", "", s)
    return re.sub(r"[^0-9a-z가-힣]", "", s)

def km(a,b):
    dy=(float(a["latitude"])-float(b["latitude"]))*111
    dx=(float(a["longitude"])-float(b["longitude"]))*111*math.cos(math.radians(float(a["latitude"])))
    return round(math.hypot(dx,dy),3)

def coord_address(lon,lat):
    docs=api("geo/coord2address.json",{"x":lon,"y":lat})
    if not docs: return {}
    d=docs[0]
    road=d.get("road_address") or {}
    parcel=d.get("address") or {}
    return {"roadAddress":road.get("address_name",""),"parcelAddress":parcel.get("address_name",""),
            "sido":(road.get("region_1depth_name") or parcel.get("region_1depth_name","")),
            "sigungu":(road.get("region_2depth_name") or parcel.get("region_2depth_name","")),
            "eupmyeondong":(road.get("region_3depth_name") or parcel.get("region_3depth_name",""))}

def coord_region(lon,lat):
    docs=api("geo/coord2regioncode.json",{"x":lon,"y":lat})
    if not docs:return {}
    d=next((x for x in docs if x.get("region_type")=="B"),docs[0])
    return {"sido":d.get("region_1depth_name",""),"sigungu":d.get("region_2depth_name",""),"eupmyeondong":d.get("region_3depth_name","")}

def main():
    report_rows=[]
    for i,c in enumerate(courses,1):
        name=c.get("name","").strip()
        stored=c.get("coordinates") or {}
        lat,lon=stored.get("latitude"),stored.get("longitude")
        rec={"id":c.get("id"),"name":name,"regionStored":c.get("region"),
             "cityStored":c.get("city",""),"addressStored":c.get("address",""),
             "coordinatesStored":stored,"issues":[]}
        try:
            # Search only exact/close golf-course category entries. Never accept ATMs or unrelated businesses.
            docs=api("search/keyword.json",{"query":name,"size":15})
            target=norm(name)
            candidates=[]
            for d in docs:
                category=d.get("category_name","")
                if "골프장" not in category: continue
                place=norm(d.get("place_name",""))
                score=SequenceMatcher(None,target,place).ratio() if target and place else 0
                if target and (target==place or target in place or place in target or score>=0.76):
                    p={"placeName":d.get("place_name",""),"category":category,"phone":d.get("phone",""),
                       "latitude":float(d["y"]),"longitude":float(d["x"]),"score":round(score,3)}
                    if lat is not None and lon is not None:
                        p["distanceFromStoredKm"]=km({"latitude":lat,"longitude":lon},p)
                    candidates.append(p)
            candidates.sort(key=lambda p:(p.get("distanceFromStoredKm",9999),-p["score"]))
            if candidates:
                rec["golfPlaceCandidates"]=candidates[:5]
                best=candidates[0]
                rec["matchedGolfPlace"]=best
                # Independently reverse-geocode the matched golf-course place itself.
                # Do not use the stored coordinate's address as a substitute for the course address.
                rec["matchedPlaceAddress"]=coord_address(best["longitude"],best["latitude"])
                rec["matchedPlaceRegion"]=coord_region(best["longitude"],best["latitude"])
                if len(candidates)>1 and candidates[0]["score"]==candidates[1]["score"] and abs(candidates[0].get("distanceFromStoredKm",9999)-candidates[1].get("distanceFromStoredKm",9999))<1:
                    rec["issues"].append("AMBIGUOUS_GOLF_PLACE_MATCH")
                if lat is not None and lon is not None:
                    rec["coordinateDistanceKm"]=best.get("distanceFromStoredKm")
                    if rec["coordinateDistanceKm"]>2: rec["issues"].append("COURSE_COORDINATE_DIFFERS_FROM_MATCHED_PLACE")
                else:
                    rec["suggestedCoordinates"]={"latitude":best["latitude"],"longitude":best["longitude"]}
                # Region validation is based on the matched golf-course place, not a possibly
                # incorrect stored coordinate. Keep UI region grouping separate from legal address naming.
                expected_place_region=rec["matchedPlaceRegion"].get("sido","")
                stored_region=str(c.get("region",""))
                region_aliases={
                    "강원특별자치도":["강원도","강원"],
                    "전북특별자치도":["전북특별자치도","전라북도","전북"],
                    "전남광주통합특별시":["전라남도","전남","광주광역시","광주"],
                    "경상북도":["경상북도","경북"],
                    "경상남도":["경상남도","경남"],
                    "충청북도":["충청북도","충북"],
                    "충청남도":["충청남도","충남"],
                    "전라남도":["전라남도","전남"],
                    "경기도":["경기도","경기"],
                    "제주특별자치도":["제주특별자치도","제주"],
                }
                accepted=region_aliases.get(expected_place_region,[expected_place_region])
                if expected_place_region and stored_region and not any(alias in stored_region for alias in accepted):
                    rec["issues"].append("STORED_REGION_DIFFERS_FROM_MATCHED_GOLF_PLACE")
            else:
                rec["issues"].append("NO_VERIFIED_GOLF_CATEGORY_MATCH")

            # Reverse-geocode the stored coordinates independently; this is the primary check of current coordinates.
            if lat is not None and lon is not None:
                rec["coordinateAddress"]=coord_address(lon,lat)
                rec["coordinateRegion"]=coord_region(lon,lat)
                ca=rec["coordinateAddress"]
                if ca.get("roadAddress") or ca.get("parcelAddress"):
                    rec["coordinateAddressText"]=ca.get("roadAddress") or ca.get("parcelAddress")
                expected=rec["coordinateRegion"].get("sido","")
                stored_text=(c.get("address","")+" "+c.get("city","")).strip()
                if expected and stored_text:
                    # Legacy Jeonnam/Gwangju UI groupings may reverse-geocode under the merged
                    # administrative name returned by the current Local API.
                    aliases={
                        "강원특별자치도":["강원","강원도"],
                        "전북특별자치도":["전북","전라북도"],
                        "전남광주통합특별시":["전남","전라남도","광주"],
                        "경상북도":["경북"],"경상남도":["경남"],
                        "충청북도":["충북"],"충청남도":["충남"],
                        "전라남도":["전남"],"경기도":["경기"],
                        "제주특별자치도":["제주"]
                    }
                    allowed=aliases.get(expected,[expected.replace("특별자치","")])
                    if not any(a in stored_text for a in allowed) and expected not in stored_text:
                        rec["issues"].append("STORED_ADDRESS_DOES_NOT_MATCH_COORDINATE_REGION")
                if not c.get("address"):
                    rec["issues"].append("MISSING_ADDRESS")
                if not c.get("city"):
                    rec["issues"].append("MISSING_CITY")
            else:
                rec["issues"].append("MISSING_COORDINATES")
                if candidates:
                    best=candidates[0]
                    rec["suggestedCoordinateAddress"]=coord_address(best["longitude"],best["latitude"])
            # Existing coordinates must agree with the matched golf place, otherwise do not auto-correct.
            if rec.get("coordinateDistanceKm") is not None and rec["coordinateDistanceKm"]>2:
                rec["issues"].append("REQUIRES_MANUAL_COORDINATE_REVIEW")
        except Exception as e:
            rec["issues"].append("LOOKUP_ERROR")
            rec["error"]=str(e)[:300]
        if rec["issues"]: report_rows.append(rec)
        if i%50==0: print(f"Audited {i}/{len(courses)}",flush=True)

    report={"generatedAt":datetime.now(timezone.utc).isoformat(),"provider":"Kakao Local golf-category keyword search + coordinate reverse geocoding",
            "totalCourses":len(courses),"flaggedCount":len(report_rows),"flagged":report_rows}
    Path("golf-course-address-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    counts=Counter(issue for row in report_rows for issue in row["issues"])
    print(json.dumps({"total":len(courses),"flagged":len(report_rows),"issueTypes":counts},ensure_ascii=False))

if __name__=="__main__": main()
