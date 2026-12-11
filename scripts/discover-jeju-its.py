import re, json, urllib.request, urllib.parse
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

BASE = "https://www.jejuits.go.kr"
PAGE = BASE + "/jido/mainView.do?DEVICE_KIND=CCTV"
HEADERS = {
 "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
 "Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
 "Accept-Language":"ko-KR,ko;q=0.9,en-US;q=0.8",
 "Referer":BASE+"/",
}
def get(url, referer=None):
 h=dict(HEADERS)
 if referer: h["Referer"]=referer
 req=urllib.request.Request(url,headers=h)
 with urllib.request.urlopen(req,timeout=20) as r:
  return r.status,r.headers.get("Content-Type",""),r.read(3_000_000).decode("utf-8","replace")
try:
 status,ctype,html=get(PAGE)
 print("PAGE_STATUS",status,"CONTENT_TYPE",ctype,"LENGTH",len(html))
 print("PAGE_TITLE",re.search(r"<title[^>]*>(.*?)</title>",html,re.I|re.S).group(1).strip() if re.search(r"<title[^>]*>(.*?)</title>",html,re.I|re.S) else "none")
 print("HTML_HEAD",html[:1200].replace("\\n"," ")[:1200])
except Exception as e:
 print("PAGE_FETCH_ERROR",repr(e))
 raise
scripts=re.findall(r'<script[^>]+src=["\\']([^"\\']+)["\\']',html,re.I)
print("SCRIPT_COUNT",len(scripts))
needles=re.compile(r"cctv|camera|hls|m3u8|media[0-9]|device_kind|facility|map",re.I)
for raw in scripts:
 url=urljoin(PAGE,raw)
 try:
  st,ct,js=get(url,PAGE)
  matches=[]
  for line in js.splitlines():
   if needles.search(line):
    matches.append(line.strip()[:500])
  if matches:
   print("\\nJS_FILE",url,"STATUS",st,"LEN",len(js))
   for line in matches[:60]: print("JS_MATCH",line)
 except Exception as e: print("JS_FETCH_ERROR",url,repr(e))
# Also inspect inline scripts for API route strings.
for block in re.findall(r"<script[^>]*>(.*?)</script>",html,re.I|re.S):
 for line in block.splitlines():
  if needles.search(line): print("INLINE_MATCH",line.strip()[:500])
