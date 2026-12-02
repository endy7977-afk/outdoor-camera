# CCTV 상태 관리 기준

이 문서는 전국 골프장 CCTV 등록 데이터의 상태를 API 목록 조회와 개별 영상 재생으로 분리해 관리하기 위한 기준이다.

## 1. 상태 영역 분리

### API / 목록 조회 상태
- `available`: ITS CCTV 목록 API가 정상 응답하고 유효한 JSON을 반환
- `timeout`: 요청 시간 초과
- `upstream-error`: ITS 측 HTTP 오류 또는 비정상 응답
- `not-tested`: 아직 조회하지 않음

API 오류만으로 등록된 개별 CCTV를 고장 처리하거나 삭제하지 않는다.

### 개별 영상 상태
- `verified`: 실제 웹사이트 브라우저에서 영상 재생 확인
- `stream-responsive`: 영상 서버/HLS 응답은 확인했으나 브라우저 재생은 미확인
- `unavailable`: 개별 영상 서버 또는 HLS 요청 실패 확인
- `url-expired-suspected`: 기존 주소가 만료된 것으로 의심되나 재발급 여부 미확인
- `browser-check-required`: 자동 검사만으로 재생 여부를 판정할 수 없음
- `not-tested`: 미검증

## 2. 카메라별 기록 권장 필드

각 `roadCameras[]` 항목에 다음 필드를 사용한다.

- `playbackStatus`: 위 개별 영상 상태 중 하나
- `playbackCheckedDate`: 마지막 실제 재생 확인일 (YYYY-MM-DD)
- `lastHealthCheckAt`: 마지막 자동 점검 시각 (ISO 8601)
- `healthCheckStatus`: 자동 점검 결과
- `healthCheckReason`: 실패 원인 요약
- `sourceUrl`: 원본 영상 주소
- `url`: 사이트에서 사용하는 Worker 프록시 주소

확인하지 않은 상태를 정상으로 추정하지 않는다. 기존 검증 기록은 새 점검이 실패하더라도 즉시 삭제하지 말고, 마지막 정상 확인일을 보존한다.

## 3. 운영 원칙

1. API 목록 조회 장애와 개별 CCTV 영상 장애를 별도 기록한다.
2. API가 일시 중단되어도 기존 CCTV 데이터와 마지막 정상 재생 기록을 보존한다.
3. 자동 점검 실패 1회만으로 카메라를 삭제하거나 영구 장애로 확정하지 않는다.
4. 실제 브라우저 재생 확인과 HTTP/HLS 응답 확인을 구분한다.
5. 재생 주소가 바뀌면 원본 주소와 프록시 주소를 함께 갱신하고 다시 검증한다.
6. API 호출량과 영상 서버 부하를 고려해 점검 주기를 제한하고 캐시를 사용한다.

## 4. 현재 기준 사례

- 레이크사이드CC ITS CCTV 3개: 2026-12-02 실제 사이트 재생 확인 완료.
- 제이드팰리스GC: 주변 CCTV 목록 API 조회 단계에서 연결 실패. 개별 CCTV 장애로 분류하지 않는다.
