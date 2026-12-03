# 아웃도어 카메라 | OUTDOOR CAMERA

대한민국 야외·관광·레저 현장 영상과 장소 정보를 모아 제공하는 정적 웹 MVP입니다.

## 현재 구현
- 14개 카테고리 및 카테고리별 독립 페이지(category.html)
- 첫 화면에서 카테고리 선택 후 새 페이지로 이동
- 장소 검색, 지역 필터, 즐겨찾기(localStorage)
- data/cameras.json을 장소 정보의 단일 원본으로 사용
- 광고 영역 자리 표시 및 모바일 반응형 UI
- 공식 원본 페이지로 연결하는 초기 장소 6개

## 배포
GitHub Pages에서 Deploy from a branch, main, /(root)를 선택합니다. JSON fetch를 사용하므로 로컬 파일을 직접 열지 말고 웹서버에서 실행하세요.

## 영상 권리 원칙
초기 6개 장소는 공식 원본 페이지로 연결하는 link-only 항목이며, 사이트 내부 임베딩 또는 상업적 재사용 권한은 확인되지 않았습니다. 공개 영상이라도 무단 복제·재송출하지 않습니다. 임베딩과 광고가 허용되는지 제공기관의 이용조건을 확인한 뒤에만 사이트 내 재생을 추가합니다. 확인되지 않은 영상에는 LIVE 표시를 하지 않습니다.

## 데이터 카탈로그
카테고리 페이지는 `camera-database.js`의 공통 로더를 통해 `data/camera-database.json`의 카테고리별 경로를 조회합니다. 선택된 카테고리의 JSON 파일만 요청하며, 스키장·명산·골프장 데이터는 각각 `data/ski-resorts.json`, `data/mountain-cameras.json`, `data/golf-courses.json`에서 관리합니다. 나머지 장소 목록은 `data/cameras.json`에 카테고리 필드와 함께 저장합니다. 이 JSON 카탈로그는 GitHub Pages 정적 호스팅에서 동작하며, 서버형 데이터베이스로 전환할 때도 공통 로더를 유지할 수 있습니다.

## HTTPS 영상 중계 Worker (Cloudflare)

GitHub Pages는 정적 호스팅이므로 HTTP 기반 HLS 영상을 직접 중계할 수 없습니다. 이를 위해 `worker/` 디렉터리에 Cloudflare Workers용 중계 코드를 별도로 둡니다.

### 지원 대상 (초기 단계)
- 하이원: 공개 HLS 경로 `59.30.12.195:1935/live/_definst_/`
- 곤지암: `konjiam.live.cdn.cloudn.co.kr/konjiam/`
- 무주: `muju.cache.cdn.cloudn.co.kr/mujuresort/` (서명 URL이 유효한 동안만)

허용된 호스트와 경로만 프록시하며, 임의 URL 프록시는 차단합니다. HLS 플레이리스트 안의 하위 플레이리스트·세그먼트·키 URI도 Worker 주소로 다시 작성합니다. 다른 출처의 웹페이지에서 호출하는 요청은 CORS 단계에서 차단합니다.

### 배포 방법
1. Cloudflare 계정에서 Workers & Pages를 엽니다.
2. 로컬에 저장소를 내려받고 `worker/` 폴더로 이동합니다.
3. Wrangler를 설치하고 Cloudflare 계정에 로그인합니다.
   `npm install -g wrangler`
   `wrangler login`
4. `worker/` 폴더에서 `wrangler deploy`를 실행합니다.
5. 배포가 끝나면 `https://outdoor-camera-stream-proxy.<계정>.workers.dev` 형태의 주소가 발급됩니다.

### 주의
- Worker 코드와 설정은 저장소에 추가했지만, Cloudflare 계정 인증 및 실제 배포는 계정 소유자가 수행해야 합니다.
- Worker 배포 후 실제 발급된 주소를 확인해야 웹사이트의 HLS 플레이어에 연결할 수 있습니다. 배포 전에는 기존 영상 연결을 변경하지 않습니다.
- 스트림 제공자의 이용약관·접근 제한·재송출 권리를 확인해야 합니다. 이 Worker는 공개된 원본 요청을 HTTPS로 전달하는 기술 구성일 뿐, 영상 재사용 권한을 부여하지 않습니다.
- 무주 스트림은 원본 서버가 발급하는 서명 URL이 만료되면 재생되지 않습니다. 주소 갱신은 별도 조사·구현 대상입니다.
