const categories=[{id:"ski",name:"스키장",icon:"⛷️"},{id:"mountain",name:"명산",icon:"⛰️"},{id:"golf",name:"골프장",icon:"⛳"},{id:"fishing",name:"낚시 포인트",icon:"🎣"},{id:"camping",name:"캠핑장",icon:"🏕️"},{id:"water",name:"수상레저",icon:"🏄"},{id:"tour",name:"관광명소",icon:"🏙️"},{id:"beach",name:"해수욕장·해변",icon:"🏖️"},{id:"themepark",name:"테마파크",icon:"🎡"},{id:"concert",name:"콘서트·공연장",icon:"🎤"},{id:"stadium",name:"스포츠 경기장",icon:"🏟️"},{id:"festival",name:"축제·지역행사",icon:"🎪"},{id:"traffic",name:"도로·교통",icon:"🚗"},{id:"port",name:"항구·여객선",icon:"⚓"}];const $=s=>document.querySelector(s),params=new URLSearchParams(location.search),selected=params.get("category")||"all";const STREAM_PROXY_BASE="https://outdoor-camera-stream-proxy.endy7977.workers.dev";function resolveStreamUrl(raw){try{const u=new URL(raw);const proxied=(u.hostname==="59-30-12-195.sslip.io"&&u.protocol==="http:"&&u.port==="1935"&&u.pathname.startsWith("/live/_definst_/"))||(u.hostname==="konjiam.live.cdn.cloudn.co.kr"&&u.protocol==="http:"&&u.pathname.startsWith("/konjiam/"))||(u.hostname==="118.46.149.144"&&u.protocol==="http:"&&u.port==="8080"&&u.pathname.startsWith("/ramdisk/"));return proxied?STREAM_PROXY_BASE+"/?url="+encodeURIComponent(u.toString()):raw;}catch{return raw;}}let cameras=[],skiResorts=[],selectedSkiId=null,mountainCameras=[],selectedMountainId=null,favorites=[];try{favorites=JSON.parse(localStorage.getItem("oc-favorites")||"[]");if(!Array.isArray(favorites))favorites=[];}catch{favorites=[];}let favoritesOnly=false;function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}function renderCategories(){const grid=$("#categoryGrid");if(!grid)return;const all=[...categories,{id:"all",name:"전체 카테고리",icon:"🌏"}];grid.innerHTML=all.map(c=>'<a class="category" href="category.html?category='+encodeURIComponent(c.id)+'"><span class="category-icon">'+c.icon+'</span><strong>'+c.name+'</strong><span class="category-arrow">↗</span></a>').join("");}function initHlsPlayers(root){
  const videos=[...root.querySelectorAll("video[data-stream]")];
  if(!videos.length)return;
  const startVideo=video=>{
    if(video.dataset.started==="true")return;
    video.dataset.started="true";
    const card=video.closest(".ski-cam-card");
    const status=card?.querySelector("[data-player-status]");
    const button=card?.querySelector("[data-play-stream]");
    const stream=video.dataset.stream;
    let hls=null, noticeTimer=null, attempts=0, destroyed=false;
    video.muted=true;video.playsInline=true;video.preload="auto";
    const message=value=>{if(status){status.textContent=value;status.hidden=false;}};
    const hideStatus=()=>{if(status)status.hidden=true;};
    const clearNotice=()=>{if(noticeTimer){clearTimeout(noticeTimer);noticeTimer=null;}};
    const showRetry=value=>{clearNotice();message(value||"영상 연결이 지연되고 있습니다.");if(button){button.hidden=false;button.disabled=false;button.textContent="다시 시도";}};
    const connecting=()=>{if(button)button.hidden=true;message(attempts>1?"영상 재연결 중입니다. 잠시 기다려 주세요.":"영상 연결 중입니다. 첫 재생까지 30초 이상 걸릴 수 있습니다.");};
    const cleanup=()=>{if(hls){hls.destroy();hls=null;}};
    const play=()=>video.play().catch(()=>{if(!destroyed)showRetry("자동 재생이 제한됐습니다. 다시 시도해 주세요.");});
    const slowNotice=()=>{clearNotice();noticeTimer=setTimeout(()=>{if(!destroyed&&video.readyState<3)message("영상 수신 대기 중입니다. 원본 서버 응답이 늦을 수 있습니다.");},12000);};
    video.addEventListener("playing",()=>{clearNotice();if(button)button.hidden=true;hideStatus();});
    video.addEventListener("waiting",()=>{if(video.readyState<3)message("영상 데이터를 불러오는 중입니다…");});
    video.addEventListener("stalled",()=>{if(video.readyState<3)message("영상 수신이 지연되고 있습니다…");});
    const attach=()=>{
      attempts++;connecting();slowNotice();
      if(video.canPlayType("application/vnd.apple.mpegurl")){
        video.src=stream;video.load();play();return;
      }
      if(!(window.Hls&&window.Hls.isSupported())){showRetry("이 브라우저에서는 HLS 재생을 지원하지 않습니다.");return;}
      cleanup();
      hls=new Hls({
        enableWorker:true,lowLatencyMode:false,startPosition:-1,
        backBufferLength:20,maxBufferLength:20,maxMaxBufferLength:40,
        manifestLoadingTimeOut:20000,manifestLoadingMaxRetry:5,manifestLoadingRetryDelay:1000,
        levelLoadingTimeOut:20000,levelLoadingMaxRetry:5,levelLoadingRetryDelay:1000,
        fragLoadingTimeOut:30000,fragLoadingMaxRetry:6,fragLoadingRetryDelay:1000,
        testBandwidth:false
      });
      hls.attachMedia(video);
      hls.on(Hls.Events.MEDIA_ATTACHED,()=>hls.loadSource(stream));
      hls.on(Hls.Events.MANIFEST_PARSED,play);
      hls.on(Hls.Events.ERROR,(_,data)=>{
        if(!data.fatal)return;
        if(data.type===Hls.ErrorTypes.NETWORK_ERROR&&hls){message("원본 영상 서버 응답 대기 중… 자동 재연결을 시도합니다.");hls.startLoad();return;}
        if(data.type===Hls.ErrorTypes.MEDIA_ERROR&&hls){message("영상 재생 오류를 복구하고 있습니다…");hls.recoverMediaError();return;}
        cleanup();
        if(attempts<3)setTimeout(()=>{if(!destroyed)attach();},1500*attempts);
        else showRetry("영상 연결에 실패했습니다. 다시 시도 버튼을 눌러 주세요.");
      });
    };
    const retry=()=>{destroyed=false;attempts=0;clearNotice();cleanup();video.pause();video.removeAttribute("src");video.load();attach();};
    if(button)button.addEventListener("click",retry);
    attach();
  };
  videos.forEach(video=>{
    if(video.dataset.initialized==="true")return;
    video.dataset.initialized="true";
    const status=video.closest(".ski-cam-card")?.querySelector("[data-player-status]");
    if(status){status.textContent="재생 대기 중 · 화면에 가까워지면 연결합니다.";status.hidden=false;}
  });
  if("IntersectionObserver" in window){
    const observer=new IntersectionObserver(entries=>{
      entries.forEach(entry=>{if(entry.isIntersecting){observer.unobserve(entry.target);startVideo(entry.target);}});
    },{rootMargin:"350px 0px",threshold:0.01});
    videos.forEach(video=>observer.observe(video));
  }else videos.forEach(startVideo);
}function renderSkiPicker(){const picker=$("#skiResortPicker"),panel=$("#skiWebcamPanel");if(!picker||!panel)return;const resortMarks={yongpyong:"🏔️",high1:"🌄",vivaldi:"❄️",muju:"🏔️",phoenix:"❄️",oakvalley:"🌲",wellihilli:"⛷️",konjiam:"🍃",jisan:"🌲",edenvalley:"❄️",alpensia:"🏔️",elysian:"🌲",oto:"❄️"};picker.innerHTML=skiResorts.map(r=>'<button type="button" class="ski-resort '+(r.id===selectedSkiId?"is-selected":"")+'" data-ski="'+esc(r.id)+'" aria-pressed="'+(r.id===selectedSkiId)+'">' +(r.logo_url?'<span class="ski-logo"><img src="'+esc(r.logo_url)+'" alt="'+esc(r.name)+' 공식 로고" loading="lazy"></span>':'<span class="ski-logo ski-logo-wordmark" aria-label="'+esc(r.name)+'">'+esc(r.logo_text||r.name)+'</span>')+'<strong>'+esc(r.name)+'</strong></button>').join("");picker.querySelectorAll("[data-ski]").forEach(b=>b.addEventListener("click",()=>{selectedSkiId=b.dataset.ski;renderSkiPicker();}));const resort=skiResorts.find(r=>r.id===selectedSkiId);if(!resort){panel.innerHTML="";return;}const webcams=Array.isArray(resort.webcams)?resort.webcams:[];const cards=webcams.length?webcams.map((cam,i)=>'<article class="ski-cam-card"><h3><span class="cam-number">'+(i+1)+'</span>'+esc(cam.name||("웹캠 "+(i+1)))+'</h3>'+(cam.stream_url?'<div class="ski-video-frame"><video class="ski-hls-video" controls muted autoplay playsinline preload="metadata" data-stream="'+esc(resolveStreamUrl(cam.stream_url))+'" aria-label="'+esc(resort.name+" "+(cam.name||"웹캠"))+'"></video><p class="ski-player-status" data-player-status hidden></p><button type="button" class="ski-play-button" data-play-stream hidden>다시 시도</button></div>':(cam.embed_allowed&&cam.embed_url?'<div class="ski-video-frame"><iframe src="'+esc(cam.embed_url)+'" title="'+esc(resort.name+" "+(cam.name||"웹캠"))+'" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen loading="lazy"></iframe></div>':'<div class="ski-video-placeholder"><span>📹</span><strong>'+esc(cam.name||("웹캠 "+(i+1)))+'</strong><p>공식 웹캠 페이지에서 영상을 확인할 수 있습니다.</p></div>'))+(cam.url?'<a class="ski-source-link" href="'+esc(cam.url)+'" target="_blank" rel="noopener noreferrer">공식 웹캠에서 영상 보기 ↗</a>':'')+'</article>').join(""):'<div class="ski-no-cams">아직 등록된 웹캠이 없습니다.<br><small>공식 웹캠 주소와 이용 조건을 확인한 뒤 추가합니다.</small></div>';panel.innerHTML='<div class="ski-panel-heading"><div><h2>'+esc(resort.name)+'</h2><span>'+esc(resort.region||"") + '</span></div><span class="source-status">'+webcams.length+'개 웹캠</span></div><div class="ski-cam-list">'+cards+'</div>';initHlsPlayers(panel);}
const mountainMapShape='<img class="korea-outline" src="assets/korea-outline.svg" alt="대한민국 지도 윤곽">';
let selectedMountainRegion=null;
const MOUNTAIN_REGIONS=[
{id:"seoul",name:"서울특별시",x:37.5,y:19.5},{id:"gyeonggi",name:"경기도",x:43,y:25},
{id:"gangwon",name:"강원특별자치도",x:68,y:18},{id:"chungbuk",name:"충청북도",x:61,y:39},
{id:"chungnam",name:"충청남도",x:40,y:44},{id:"jeonbuk",name:"전북특별자치도",x:50,y:57},
{id:"jeonnam",name:"전라남도",x:38,y:73},{id:"gyeongbuk",name:"경상북도",x:76,y:43},
{id:"gyeongnam",name:"경상남도",x:62,y:68},{id:"daegu",name:"대구광역시",x:78,y:56},
{id:"busan",name:"부산광역시",x:83,y:72},{id:"jeju",name:"제주특별자치도",x:25,y:94}
];
const MOUNTAIN_REGION_ALIASES={"서울":"seoul","서울특별시":"seoul","경기":"gyeonggi","경기도":"gyeonggi","인천":"gyeonggi","인천광역시":"gyeonggi","강원":"gangwon","강원도":"gangwon","강원특별자치도":"gangwon","충북":"chungbuk","충청북도":"chungbuk","충남":"chungnam","충청남도":"chungnam","대전":"chungnam","대전광역시":"chungnam","세종":"chungnam","세종특별자치시":"chungnam","전북":"jeonbuk","전라북도":"jeonbuk","전북특별자치도":"jeonbuk","전남":"jeonnam","전라남도":"jeonnam","광주":"jeonnam","광주광역시":"jeonnam","경북":"gyeongbuk","경상북도":"gyeongbuk","경남":"gyeongnam","경상남도":"gyeongnam","울산":"gyeongnam","울산광역시":"gyeongnam","대구":"daegu","대구광역시":"daegu","부산":"busan","부산광역시":"busan","제주":"jeju","제주특별자치도":"jeju"};
function mountainRegionId(camera){return MOUNTAIN_REGION_ALIASES[camera.region]||null;}
function renderMountainMap(){
 const map=$("#mountainMap"),panel=$("#mountainWebcamPanel"),list=$("#mountainRegionList");if(!map||!panel||!list)return;
 const counts={};mountainCameras.forEach(c=>{const id=mountainRegionId(c);if(id)counts[id]=(counts[id]||0)+1;});
 const regionButtons=MOUNTAIN_REGIONS.map(r=>'<button type="button" class="mountain-region-hit '+(r.id===selectedMountainRegion?'is-selected':'')+'" data-region="'+r.id+'" style="left:'+r.x+'%;top:'+r.y+'%" aria-pressed="'+(r.id===selectedMountainRegion)+'"><span>'+esc(r.name)+'</span>'+(counts[r.id]?'<small>'+counts[r.id]+'</small>':'')+'</button>').join("");
 map.innerHTML=mountainMapShape+'<div class="mountain-region-layer">'+regionButtons+'</div>';
 map.querySelectorAll("[data-region]").forEach(b=>b.addEventListener("click",()=>{selectedMountainRegion=b.dataset.region;selectedMountainId=null;renderMountainMap();if(window.matchMedia("(max-width:700px)").matches)list.scrollIntoView({behavior:"smooth",block:"start"});}));
 const region=MOUNTAIN_REGIONS.find(r=>r.id===selectedMountainRegion);
 const items=selectedMountainRegion?mountainCameras.filter(c=>mountainRegionId(c)===selectedMountainRegion):[];
 list.innerHTML=region?'<div class="mountain-region-list-heading"><strong>'+esc(region.name)+'</strong><span>'+items.length+'개 웹캠 지점</span></div>'+(items.length?'<div class="mountain-camera-picker">'+items.map(c=>'<button type="button" class="mountain-camera-choice '+(c.id===selectedMountainId?'is-selected':'')+'" data-mountain="'+esc(c.id)+'" aria-pressed="'+(c.id===selectedMountainId)+'">'+esc(c.name)+'<span>영상 보기</span></button>').join("")+'</div>':'<div class="mountain-region-empty">현재 이 지역에 등록된 산 웹캠이 없습니다.</div>'):'<div class="mountain-region-prompt">지도에서 지역을 선택하면 해당 지역의 산 웹캠 목록이 표시됩니다.</div>';
 list.querySelectorAll("[data-mountain]").forEach(b=>b.addEventListener("click",()=>{selectedMountainId=b.dataset.mountain;renderMountainMap();renderMountainPanel();if(window.matchMedia("(max-width:700px)").matches)panel.scrollIntoView({behavior:"smooth",block:"start"});}));
 $("#mountainCount").textContent=mountainCameras.length+"개 지점";
 renderMountainPanel();
}
function renderMountainPanel(){
 const panel=$("#mountainWebcamPanel");if(!panel)return;
 const c=mountainCameras.find(x=>x.id===selectedMountainId);
 if(!c){panel.innerHTML='<div class="mountain-empty">위 목록에서 산 웹캠을 선택하면 영상이 여기에 표시됩니다.</div>';return;}
 const isHalla=c.id.startsWith("halla-");
 const listOnly=c.mode==="official-list-only";
 const maintenance=c.connection_status==="maintenance";
 const status=maintenance?"재생 점검":isHalla||listOnly?"공식 페이지 연결":"실시간영상";
 const title=maintenance?esc(c.name)+" 영상은 현재 재생 상태 확인이 필요합니다.":isHalla?"한라산 CCTV는 제주도 공식 사이트에서 확인해 주세요.":listOnly?esc(c.provider)+" 실시간 관광영상 목록에서 지점을 선택해 주세요.":"공식 실시간 영상을 확인해 주세요.";
 const detail=maintenance?(c.status_note||"공식 영상의 재생 상태를 확인 중입니다."):isHalla?"제주도 공식 페이지에서 카메라 지점을 선택할 수 있습니다.":listOnly?"해당 지점은 공식 사이트의 관광지 목록에서 선택해야 합니다.":"공식 실시간 영상 플레이어를 이 화면에서 바로 재생합니다.";
 const content=maintenance
   ?'<div class="mountain-external-only"><span>⚠️</span><strong>'+title+'</strong><p>'+detail+'</p><a class="mountain-open-source" href="'+esc(c.url)+'" target="_blank" rel="noopener noreferrer">공식 영상 페이지에서 확인 ↗</a></div>'
   :(isHalla||listOnly)
   ?'<div class="mountain-external-only"><span>📹</span><strong>'+title+'</strong><p>'+detail+'</p><a class="mountain-open-source" href="'+esc(c.url)+'" target="_blank" rel="noopener noreferrer">'+(isHalla?"한라산 공식 CCTV 열기":esc(c.provider)+" 실시간영상 열기")+' ↗</a></div>'
   :'<div class="mountain-video-frame" style="width:100%;aspect-ratio:16/9;overflow:hidden;border-radius:12px;background:#101820"><iframe src="'+esc(c.url)+'" title="'+esc(c.name)+' 공식 실시간영상" style="display:block;width:100%;height:100%;border:0" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen loading="lazy"></iframe></div>';
 panel.innerHTML='<article class="mountain-selected-camera"><div class="mountain-selected-heading"><div><span class="eyebrow">'+esc(c.region)+' · '+esc(c.mountain)+'</span><h2>'+esc(c.name)+'</h2></div><span class="mountain-status">'+status+'</span></div>'+content+'<div class="mountain-source-row"><span>제공기관: '+esc(c.provider)+'</span><a href="'+esc(c.url)+'" target="_blank" rel="noopener noreferrer">공식 영상 페이지 ↗</a></div></article>';
}
let golfCourses=[],selectedGolfRegion="경기도",selectedGolfCourseId=null,golfHlsPlayers=[];
const GOLF_FAVORITES_KEY="oc-golf-favorites-v1",GOLF_RECENTS_KEY="oc-golf-recents-v1";
const GOLF_ID_MERGES={"directory-042":"kgba-8-01","directory-041":"kgba-8-11","directory-118":"kgba-8-10","directory-126":"kgba-8-05","directory-130":"kgba-8-07","directory-125":"kgba-8-09","directory-129":"kgba-8-16","directory-044":"kgba-8-13","directory-133":"shineville-park","directory-075":"kgba-1-02","directory-017":"kgba-1-25","directory-329":"kgba-1-09","directory-391":"bearcreek-pocheon","kgba-2-10":"directory-062","directory-045":"directory-062","hallim-anseong":"directory-484"};

function readGolfStore(key){try{const v=JSON.parse(localStorage.getItem(key)||"[]");return Array.isArray(v)?v:[]}catch{return[]}}
function writeGolfStore(key,value){try{localStorage.setItem(key,JSON.stringify(value))}catch(e){console.warn(e)}}
let golfFavorites=readGolfStore(GOLF_FAVORITES_KEY),golfRecents=readGolfStore(GOLF_RECENTS_KEY),golfFilter="all",golfSearch="";
function renderGolfExperience(){
 golfHlsPlayers.forEach(p=>{try{p.destroy();}catch(e){}});golfHlsPlayers=[];
 const regionPicker=$("#golfRegionPicker"),coursePicker=$("#golfCoursePicker"),panel=$("#golfWebcamPanel");
 if(!regionPicker||!coursePicker||!panel)return;
 const regions=["경기도","강원도","충청북도","충청남도","경상북도","경상남도","전북특별자치도","전라남도","제주특별자치도","서울특별시","인천광역시","광주광역시","대구광역시","부산광역시","울산광역시"];
 const courses=golfCourses.filter(c=>c.region===selectedGolfRegion);
 const gyeonggiZones=[
  {id:"north",name:"북부",cities:["포천","파주","양주","동두천","연천","의정부"]},
  {id:"northeast",name:"동북부",cities:["가평","남양주","구리"]},
  {id:"east",name:"동부",cities:["여주","이천","양평","광주","하남"]},
  {id:"central",name:"중부",cities:["성남","용인","수원","안양","군포","의왕","과천"]},
  {id:"south",name:"남부",cities:["안성","평택","오산","화성"]},
  {id:"west",name:"서부",cities:["고양","김포","시흥","안산","부천","광명"]}
 ];
 const courseCity=c=>[c.city,c.address,c.name].filter(Boolean).join(" ");
 const zoneFor=c=>{const place=[c.city,c.address].filter(Boolean).join(" ");const byAddress=gyeonggiZones.find(z=>z.cities.some(city=>place.includes(city)));if(byAddress)return byAddress.id;const byName=gyeonggiZones.find(z=>z.cities.some(city=>String(c.name||"").includes(city)));return byName?.id||"other";};
 const activeZone=selectedGolfRegion==="경기도"?window.__golfZone||"all":"all";
 const regionCourses=activeZone==="all"?courses:courses.filter(c=>zoneFor(c)===activeZone);

 if(!courses.some(c=>c.id===selectedGolfCourseId))selectedGolfCourseId=courses[0]?.id||null;
 regionPicker.innerHTML=regions.map(r=>'<button type="button" class="golf-region '+(r===selectedGolfRegion?'is-selected':'')+'" data-golf-region="'+esc(r)+'" aria-pressed="'+(r===selectedGolfRegion)+'">'+esc(r)+'<small>'+golfCourses.filter(c=>c.region===r).length+'곳</small></button>').join("");
 regionPicker.querySelectorAll("[data-golf-region]").forEach(b=>b.addEventListener("click",()=>{selectedGolfRegion=b.dataset.golfRegion;selectedGolfCourseId=null;window.__golfZone="all";renderGolfExperience();}));
 const zonePicker=$("#golfZonePicker");
 if(zonePicker){
  if(selectedGolfRegion==="경기도"){
   zonePicker.hidden=false;
   zonePicker.innerHTML='<button type="button" class="golf-zone-chip '+(activeZone==="all"?"is-selected":"")+'" data-golf-zone="all">전체 <small>'+courses.length+'곳</small></button>'+gyeonggiZones.map(z=>'<button type="button" class="golf-zone-chip '+(activeZone===z.id?"is-selected":"")+'" data-golf-zone="'+z.id+'">'+z.name+' <small>'+courses.filter(c=>zoneFor(c)===z.id).length+'곳</small></button>').join("")+(courses.some(c=>zoneFor(c)==="other")?'<button type="button" class="golf-zone-chip '+(activeZone==="other"?"is-selected":"")+'" data-golf-zone="other">기타 <small>'+courses.filter(c=>zoneFor(c)==="other").length+'곳</small></button>':"");
   zonePicker.querySelectorAll("[data-golf-zone]").forEach(b=>b.addEventListener("click",()=>{window.__golfZone=b.dataset.golfZone;selectedGolfCourseId=null;renderGolfExperience();}));
  }else{zonePicker.hidden=true;zonePicker.innerHTML="";}
 }
 const searchBox=$("#golfCourseSearch"),filters=[...document.querySelectorAll("[data-golf-filter]")],recentBox=$("#golfRecentCourses");
 if(searchBox&&searchBox.value!==golfSearch)searchBox.value=golfSearch;
 const visible=regionCourses.filter(c=>{const q=golfSearch.trim().toLocaleLowerCase(),match=!q||[c.name,c.city,c.address].filter(Boolean).join(" ").toLocaleLowerCase().includes(q),hasCam=(c.webcams||[]).length||(c.roadCameras||[]).length;return match&&(golfFilter==="all"||(golfFilter==="favorites"&&golfFavorites.includes(c.id))||(golfFilter==="cameras"&&hasCam));});
 filters.forEach(b=>{b.classList.toggle("is-selected",b.dataset.golfFilter===golfFilter);b.setAttribute("aria-pressed",String(b.dataset.golfFilter===golfFilter));});
 coursePicker.innerHTML=visible.length?visible.map(c=>'<div class="golf-course-item"><button type="button" class="golf-course '+(c.id===selectedGolfCourseId?'is-selected':'')+'" data-golf-course="'+esc(c.id)+'" aria-pressed="'+(c.id===selectedGolfCourseId)+'"><strong>'+esc(c.name)+'</strong><small>'+esc(c.city||"")+'</small></button><button type="button" class="golf-course-favorite '+(golfFavorites.includes(c.id)?'is-favorite':'')+'" data-golf-favorite="'+esc(c.id)+'" aria-label="즐겨찾기 '+(golfFavorites.includes(c.id)?'해제':'추가')+'">'+(golfFavorites.includes(c.id)?'★':'☆')+'</button></div>').join(""):'<div class="golf-empty">조건에 맞는 골프장이 없습니다.</div>';
 coursePicker.querySelectorAll("[data-golf-course]").forEach(b=>b.addEventListener("click",()=>{selectedGolfCourseId=b.dataset.golfCourse;golfRecents=[selectedGolfCourseId,...golfRecents.filter(x=>x!==selectedGolfCourseId)].slice(0,3);writeGolfStore(GOLF_RECENTS_KEY,golfRecents);renderGolfExperience();}));
 coursePicker.querySelectorAll("[data-golf-favorite]").forEach(b=>b.addEventListener("click",()=>{const id=b.dataset.golfFavorite;golfFavorites=golfFavorites.includes(id)?golfFavorites.filter(x=>x!==id):[id,...golfFavorites];writeGolfStore(GOLF_FAVORITES_KEY,golfFavorites);renderGolfExperience();}));
 if(recentBox){const items=golfRecents.map(id=>golfCourses.find(c=>c.id===id)).filter(Boolean).slice(0,3);recentBox.innerHTML=items.length?items.map(c=>'<button type="button" class="golf-recent-chip" data-golf-recent="'+esc(c.id)+'">'+esc(c.name)+'</button>').join(""):'<span class="golf-recent-empty">선택한 골프장이 여기에 표시됩니다.</span>';recentBox.querySelectorAll("[data-golf-recent]").forEach(b=>b.addEventListener("click",()=>{const c=golfCourses.find(x=>x.id===b.dataset.golfRecent);if(!c)return;selectedGolfRegion=c.region;selectedGolfCourseId=c.id;golfRecents=[c.id,...golfRecents.filter(x=>x!==c.id)].slice(0,3);writeGolfStore(GOLF_RECENTS_KEY,golfRecents);renderGolfExperience();}));}
 if(searchBox&&!searchBox.dataset.bound){searchBox.dataset.bound="1";searchBox.addEventListener("input",()=>{golfSearch=searchBox.value;renderGolfExperience();const el=$("#golfCourseSearch");if(el){el.focus();el.setSelectionRange(golfSearch.length,golfSearch.length);}});}
 filters.forEach(b=>{if(b.dataset.bound)return;b.dataset.bound="1";b.addEventListener("click",()=>{golfFilter=b.dataset.golfFilter;renderGolfExperience();});});
 const course=golfCourses.find(c=>c.id===selectedGolfCourseId);
 if(!course){panel.innerHTML='<div class="golf-empty">골프장을 선택하면 날씨 확인용 카메라가 표시됩니다.</div>';return;}
 const cams=(course.webcams||[]).slice(0,3),roads=(course.roadCameras||[]).slice().sort((x,y)=>{const dx=Number.isFinite(Number(x.distanceKm))?Number(x.distanceKm):Infinity,dy=Number.isFinite(Number(y.distanceKm))?Number(y.distanceKm):Infinity;return dx-dy;}).slice(0,Math.max(0,3-(course.webcams||[]).length));
 const cards=cams.map((cam,i)=>{
  const savedStatus=cam.playbackStatus||"browser-check-required";
  const statusText=savedStatus==="verified"?"최근 재생 확인 완료":savedStatus==="unavailable"?"현재 미재생 · 다시 확인 가능":savedStatus==="url-expired-suspected"?"주소 만료 의심":savedStatus==="stream-responsive"?"영상 서버 응답 확인":"브라우저 재생 확인 필요";
  const view=cam.type==="hls"
   ?'<div class="golf-cam-player-wrap"><video class="golf-live-video" id="golf-live-'+esc(course.id)+'-'+i+'" controls muted playsinline autoplay></video><span class="golf-live-state" data-camera-state>'+statusText+'</span><button type="button" class="golf-camera-retry" data-camera-retry hidden>이 카메라만 다시 연결</button></div>'
   :'<div class="golf-cam-placeholder"><span>⛳</span><b>'+esc(cam.name)+'</b><p>'+(cam.type==="external-page"?"외부 CCTV 서비스에서 현장 영상을 확인할 수 있습니다.":"공식 웹캠 안내 페이지에서 영상을 확인할 수 있습니다.")+'</p><a href="'+esc(cam.url)+'" target="_blank" rel="noopener noreferrer">'+esc(cam.linkLabel||(cam.type==="official-page"?"공식 안내 페이지 열기 ↗":cam.type==="external-page"?"외부 실시간 CCTV 열기 ↗":"공식 웹캠 열기 ↗"))+'</a><small class="golf-camera-status">'+statusText+'</small></div>';
  return '<article class="golf-cam-card"><div class="golf-cam-title"><span>'+(i+1)+'</span><strong>'+esc(cam.name)+'</strong><small>'+(cam.sourceLabel|| (cam.type==="official-page"?"공식 안내 페이지":cam.type==="external-page"?"외부 CCTV 서비스":"골프장 공식 웹캠")) +'</small></div><div class="golf-cam-view">'+view+'</div></article>';
 }).join("");
 const roadCards=roads.map((cam,i)=>{const km=Number(cam.distanceKm),distance=Number.isFinite(km)&&km>0?(km<1?Math.round(km*1000)+"m":"약 "+(Math.round(km*10)/10)+"km"):"거리 확인 필요",isHls=cam.type==="hls"||String(cam.cctvFormat||"").toUpperCase()==="HLS",videoId="golf-road-live-"+esc(course.id)+"-"+i,savedStatus=cam.playbackStatus||"browser-check-required",statusText=savedStatus==="verified"?"최근 재생 확인 완료":savedStatus==="unavailable"?"현재 미재생 · 다시 확인 가능":savedStatus==="url-expired-suspected"?"주소 만료 의심":savedStatus==="stream-responsive"?"영상 서버 응답 확인":"브라우저 재생 확인 필요";const view=isHls?'<div class="golf-cam-player-wrap"><video class="golf-live-video" id="'+videoId+'" controls muted playsinline autoplay preload="metadata"></video><span class="golf-live-state" data-camera-state>'+statusText+'</span><button type="button" class="golf-camera-retry" data-camera-retry hidden>이 카메라만 다시 연결</button></div>':'<div class="golf-cam-placeholder"><span>🚗</span><b>'+esc(cam.name)+'</b><p>골프장 주변 도로 영상</p><a href="'+esc(cam.url)+'" target="_blank" rel="noopener noreferrer">도로 CCTV 열기 ↗</a><small class="golf-camera-status">'+statusText+'</small></div>';return '<article class="golf-cam-card"><div class="golf-cam-title"><span>'+(cams.length+i+1)+'</span><strong>'+esc(cam.name)+'</strong><small>인근 도로 CCTV · '+distance+'</small></div><div class="golf-cam-view">'+view+'</div></article>';}).join("");
 const platformBadges=(course.bookingPlatforms||[]).map(p=>'<span class="golf-platform-badge">'+esc(p)+' 부킹</span>').join('');
panel.innerHTML='<div class="golf-course-heading"><div><span class="eyebrow">'+esc(course.region)+' · '+esc(course.city||"")+'</span><h2>'+esc(course.name)+'</h2><p>'+esc(course.address||"")+'</p><div class="golf-platform-badges">'+platformBadges+'</div></div><span class="golf-cam-count">'+Math.min(3,cams.length+roads.length)+' / 최대 3개</span></div><div class="golf-cam-grid">'+cards+roadCards+'</div>'+(cams.length+roads.length===0?'<div class="golf-empty">공식 웹캠이 확인되지 않았습니다. 가까운 도로 CCTV를 조사해 추가할 예정입니다.</div>':"")+'<div class="golf-source-note">웹캠은 날씨·현장 상태 확인용 참고 영상입니다. 실제 코스 운영 판단은 골프장 공지를 우선해 주세요.</div>';
 const startGolfHls=(video,url,fallbackUrl=null)=>{
  if(!video||!url)return;
  const wrap=video.closest(".golf-cam-player-wrap");
  const state=wrap?.querySelector(".golf-live-state");
  const retryButton=wrap?.querySelector("[data-camera-retry]");
  let player=null,attempt=0,currentUrl=url,fallbackUsed=false;
  const setState=(value,kind)=>{if(state){state.textContent=value;state.dataset.state=kind||"info";}};
  const clearPlayer=()=>{
   if(player){try{player.destroy();}catch(e){}player=null;}
   video.pause();video.removeAttribute("src");video.load();
  };
  const showRetry=(message)=>{
   setState(message,"error");
   if(retryButton)retryButton.hidden=false;
  };
  const switchToFallback=(reason)=>{
   if(!fallbackUrl||fallbackUsed||currentUrl===fallbackUrl)return false;
   fallbackUsed=true;
   if(player){try{player.destroy();}catch(e){}player=null;}
   video.pause();video.removeAttribute("src");video.load();
   currentUrl=fallbackUrl;
   setState("직접 연결이 되지 않아 기존 영상 경로로 전환 중…","warn");
   attach();
   return true;
  };
  const play=()=>video.play().then(()=>{
   if(retryButton)retryButton.hidden=true;
  }).catch(()=>setState("자동 재생 제한 · 영상의 재생 버튼을 눌러주세요","warn"));
  const attach=()=>{
   attempt++;
   if(retryButton)retryButton.hidden=true;
   setState(attempt===1?(fallbackUrl?"브라우저 직접 연결 중…":"영상 연결 중…"):"해당 카메라 재연결 중…","info");
   if(video.canPlayType("application/vnd.apple.mpegurl")){
    video.src=currentUrl;video.load();play();return;
   }
   if(!(window.Hls&&Hls.isSupported())){
    showRetry("이 브라우저는 HLS 재생을 지원하지 않습니다");return;
   }
   player=new Hls({enableWorker:true,lowLatencyMode:false,backBufferLength:20,maxBufferLength:20,manifestLoadingTimeOut:20000,manifestLoadingMaxRetry:4,manifestLoadingRetryDelay:1000,levelLoadingTimeOut:20000,levelLoadingMaxRetry:4,fragLoadingTimeOut:30000,fragLoadingMaxRetry:5});
   player.loadSource(currentUrl);player.attachMedia(video);
   player.on(Hls.Events.MANIFEST_PARSED,play);
   player.on(Hls.Events.ERROR,(_,info)=>{
    if(!info.fatal)return;
    if(switchToFallback())return;
    const message=info.type===Hls.ErrorTypes.NETWORK_ERROR?"이 카메라의 영상 서버 응답이 없습니다":"이 카메라에서 영상 재생 오류가 발생했습니다";
    showRetry(message);
    if(player){player.destroy();player=null;}
   });
  };
  video.addEventListener("playing",()=>{setState(fallbackUsed?"기존 프록시 경로로 정상 재생 중":"정상 재생 중"+(fallbackUrl?" · 브라우저 직접 연결":""),"ok");if(retryButton)retryButton.hidden=true;});
  video.addEventListener("waiting",()=>setState("영상 데이터 수신 대기 중","warn"));
  video.addEventListener("stalled",()=>setState("영상 수신 지연 · 재연결 대기","warn"));
  video.addEventListener("error",()=>{if(!switchToFallback())showRetry("개별 영상 재생 오류 · 이 카메라만 확인 필요");});
  video.addEventListener("ended",()=>setState("영상이 종료됨 · 다시 재생해 주세요","warn"));
  if(retryButton)retryButton.addEventListener("click",()=>{attempt=0;fallbackUsed=false;currentUrl=url;clearPlayer();attach();});
  attach();
 };
 const pilotDirect=roads.length>0;
 const startCoursePlayers=(freshByName={})=>{
  const golfStream=cam=>{
   const fresh=freshByName[cam.name];
   return fresh
    ?{primary:String(fresh).replace(/^http:/i,"https:"),fallback:cam.directOnly?null:"https://outdoor-camera-stream-proxy.endy7977.workers.dev/?url="+encodeURIComponent(fresh)}
    :{primary:cam.url,fallback:null};
  };
  cams.forEach((cam,i)=>{if(cam.type==="hls"){const stream=golfStream(cam);startGolfHls(document.getElementById("golf-live-"+course.id+"-"+i),stream.primary,stream.fallback);}});
  roads.forEach((cam,i)=>{if(cam.type==="hls"||String(cam.cctvFormat||"").toUpperCase()==="HLS"){const stream=golfStream(cam);startGolfHls(document.getElementById("golf-road-live-"+course.id+"-"+i),stream.primary,stream.fallback);}});
 };
 if(pilotDirect){
  const normalize=v=>String(v||"").replace(/^\s*\[[^\]]+\]\s*/,"").replace(/[\s【】()（）]/g,"").toLowerCase();
  const groups={its:[],ex:[]};
  roads.forEach(cam=>{
   const highway=/고속도로|고속국도|고속도로/.test(String(cam.sourceLabel||"")+" "+String(cam.name||""));
   groups[highway?"ex":"its"].push(cam);
  });
  const stateFor=i=>document.querySelector("#golf-road-live-"+course.id+"-"+i)?.closest(".golf-cam-player-wrap")?.querySelector(".golf-live-state");
  roads.forEach((cam,i)=>{const state=stateFor(i);if(state)state.textContent="최신 ITS CCTV 주소 조회 중…";});
  const fetchGroup=async(type,items)=>{
   if(!items.length)return [];
   const lons=items.map(c=>Number(c.coordinates.longitude)),lats=items.map(c=>Number(c.coordinates.latitude));
   const pad=0.018;
   const box={minX:Math.min(...lons)-pad,maxX:Math.max(...lons)+pad,minY:Math.min(...lats)-pad,maxY:Math.max(...lats)+pad};
   if(box.maxX-box.minX>2||box.maxY-box.minY>2)throw new Error("CCTV 검색 범위가 너무 큽니다");
   const endpoint="https://outdoor-camera-stream-proxy.endy7977.workers.dev/cctv?"+new URLSearchParams({...box,type}).toString();
   const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),12000);
   try{
    const response=await fetch(endpoint,{signal:controller.signal,cache:"no-store"});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.error||("HTTP "+response.status));
    return body.response?.data||body.data||[];
   }finally{clearTimeout(timeout);}
  };
  Promise.all([fetchGroup("its",groups.its),fetchGroup("ex",groups.ex)]).then(results=>{
   const rows=results.flat(),fresh={},used=new Set();
   roads.forEach(cam=>{
    const wanted=normalize(cam.name);
    const exact=rows.filter(row=>normalize(row.cctvname)===wanted&&!used.has(row));
    if(exact.length===1&&exact[0].cctvurl){fresh[cam.name]=exact[0].cctvurl;used.add(exact[0]);}
   });
   roads.forEach(cam=>{
    if(fresh[cam.name])return;
    const wanted=normalize(cam.name);
    const candidates=rows.filter(row=>{
     const name=normalize(row.cctvname);
     return !used.has(row)&&name&&wanted&&Math.min(name.length,wanted.length)>=5&&(name.includes(wanted)||wanted.includes(name));
    });
    if(candidates.length===1&&candidates[0].cctvurl){fresh[cam.name]=candidates[0].cctvurl;used.add(candidates[0]);}
   });
   startCoursePlayers(fresh);
   roads.forEach((cam,i)=>{if(!fresh[cam.name]){const state=stateFor(i);if(state)state.textContent="최신 목록에서 미일치 · 저장된 영상 경로로 연결 중";}});
  }).catch(error=>{
   startCoursePlayers();
   roads.forEach((cam,i)=>{const state=stateFor(i);if(state)state.textContent=(error.name==="AbortError"?"최신 주소 조회 12초 초과":"최신 주소 조회 실패")+" · 저장된 영상 경로로 연결 중";});
   console.warn("Fresh ITS CCTV lookup failed for "+course.name,error);
  });
 }else startCoursePlayers();
}
function renderPlaces(){const grid=$("#cameraGrid");if(!grid)return;const q=$("#searchInput").value.trim().toLocaleLowerCase(),region=$("#regionFilter").value,list=cameras.filter(c=>(selected==="all"||c.category===selected)&&(!q||[c.name,c.region,c.description,c.provider].join(" ").toLocaleLowerCase().includes(q))&&(!region||c.region.startsWith(region))&&(!favoritesOnly||favorites.includes(c.id)));$("#categoryTitle").textContent=selected==="all"?"전국 장소 둘러보기":(categories.find(c=>c.id===selected)?.name||"장소 둘러보기");$("#resultCount").textContent=list.length+"개 장소";grid.innerHTML=list.length?list.map(c=>'<article class="place"><small>'+esc(c.region)+' · '+esc(categories.find(x=>x.id===c.category)?.name||"기타")+'</small><h3>'+esc(c.name)+'</h3><p>'+esc(c.description||c.provider||"공식 원본 페이지 안내")+'<br>공식 원본 페이지 연결 · 임베딩 권리 미확인</p><div class="place-actions"><a href="'+esc(c.url)+'" target="_blank" rel="noopener noreferrer">원본 사이트 보기 ↗</a><button class="favorite-button" data-fav="'+esc(c.id)+'">'+(favorites.includes(c.id)?"♥":"♡")+'</button></div></article>').join(""):'<div class="empty-state"><b>등록된 장소가 없습니다.</b><p>공식 공개 영상과 이용 조건을 확인한 장소부터 추가합니다.</p></div>';document.querySelectorAll("[data-fav]").forEach(b=>b.onclick=()=>{const id=b.dataset.fav;favorites=favorites.includes(id)?favorites.filter(x=>x!==id):[...favorites,id];localStorage.setItem("oc-favorites",JSON.stringify(favorites));renderPlaces();});const fb=$("#favoritesOnly");if(fb){fb.classList.toggle("is-active",favoritesOnly);fb.setAttribute("aria-pressed",String(favoritesOnly));fb.textContent=favoritesOnly?"♥ 즐겨찾기만":"♡ 즐겨찾기";}}async function start(){if(document.body.dataset.page==="home"){renderCategories();return;}$("#categoryTitle").textContent=selected==="all"?"전국 장소 둘러보기":(categories.find(c=>c.id===selected)?.name||"장소 둘러보기");if(selected==="mountain"){ $("#generalTools").hidden=true;$("#mountainExperience").hidden=false;try{mountainCameras=await CameraDatabase.load("mountain");if(!Array.isArray(mountainCameras))throw Error("명산 데이터 형식 오류");selectedMountainId=null;renderMountainMap();return;}catch(e){$("#mountainMap").textContent="명산 카메라 목록을 불러오지 못했습니다.";console.error(e);return;}}if(selected==="golf"){ $("#generalTools").hidden=true;$("#golfExperience").hidden=false;try{const data=await CameraDatabase.load("golf");if(!data||!Array.isArray(data.courses))throw Error("골프장 데이터 형식 오류");golfCourses=data.courses;selectedGolfRegion=golfCourses.some(c=>c.region==="경기도")?"경기도":(golfCourses[0]?.region||"강원도");selectedGolfCourseId=null;golfFavorites=[...new Set(golfFavorites.map(id=>GOLF_ID_MERGES[id]||id).filter(id=>golfCourses.some(c=>c.id===id)))];golfRecents=[...new Set(golfRecents.map(id=>GOLF_ID_MERGES[id]||id).filter(id=>golfCourses.some(c=>c.id===id)))].slice(0,3);writeGolfStore(GOLF_FAVORITES_KEY,golfFavorites);writeGolfStore(GOLF_RECENTS_KEY,golfRecents);renderGolfExperience();}catch(e){$("#golfCoursePicker").textContent="골프장 목록을 불러오지 못했습니다.";console.error(e);}return;}if(selected==="ski"){ $("#generalTools").hidden=true;$("#skiExperience").hidden=false;try{skiResorts=await CameraDatabase.load("ski");if(!Array.isArray(skiResorts))throw Error("스키장 데이터 형식 오류");const resortOrder=["yongpyong","high1","muju","phoenix","wellihilli","jisan","vivaldi","oakvalley","konjiam","alpensia","elysian","oto"];skiResorts.sort((a,b)=>resortOrder.indexOf(a.id)-resortOrder.indexOf(b.id));selectedSkiId="yongpyong";renderSkiPicker();}catch(e){$("#skiResortPicker").textContent="스키장 목록을 불러오지 못했습니다.";console.error(e);}return;}try{const data=await CameraDatabase.load(selected);if(!Array.isArray(data))throw Error("장소 데이터 형식 오류");cameras=data;}catch(error){$("#cameraGrid").innerHTML='<div class="empty-state"><b>장소 정보를 불러오지 못했습니다.</b><p>잠시 후 다시 접속해 주세요.</p></div>';$("#resultCount").textContent="데이터 로딩 오류";return;}$("#searchInput").oninput=renderPlaces;$("#regionFilter").onchange=renderPlaces;$("#favoritesOnly").onclick=()=>{favoritesOnly=!favoritesOnly;renderPlaces();};$("#resetFilter").onclick=()=>{$("#searchInput").value="";$("#regionFilter").value="";favoritesOnly=false;renderPlaces();};renderPlaces();}start();