# 경상국립대 공지 알림 — 설계 (short)

## 목적
장학금·대회·지원금 공지가 새로 올라오면 아이폰 푸시 알림을 받고, 알림을 누르면 해당 게시글이 열린다.

## 목표 / 비목표
- 목표: 새 글 10분 내외 알림, 클릭 시 게시글 URL 열기, 중복 알림 없음, 비용 0원, PC 꺼져도 동작
- 비목표: 자체 iOS 앱, 게시글 본문 요약
- 안티골: 첫 실행에 과거 글 수백 개 알림 폭탄 / 관계없는 글(고향사랑기부 이벤트 등) 도배

## Approaches
1. 네이티브 iOS 앱 + 서버 — Mac·개발자 계정(연 $99) 필요. 제외.
2. PWA + Web Push — 서버 필요, iOS 설정 번거로움. 제외.
3. **ntfy 앱 + GitHub Actions 스크립트 (선택)** — 무료, 리눅스에서 개발 가능, 사용자 승인.

## 데이터 소스 (확인됨)
학교 RSS: `https://www.gnu.ac.kr/main/na/ntt/selectRssFeed.do?mi=<mi>&bbsId=<bbsId>`
item마다 title / link(`selectNttInfo.do?nttSn=...`) / pubDate.

| 게시판 | mi | bbsId | 필터 |
|---|---|---|---|
| 장학 | 1376 | 1075 | 전부 |
| 교내기관(공지사항) | 1126 | 1028 | 키워드 |
| 학술/행사 | 1131 | 1032 | 키워드 |
| 외부기관 | 1132 | 1033 | 키워드 |

키워드(내 판단, config로 수정 가능): 장학, 대회, 공모, 경진, 해커톤, 챌린지, 지원금, 지원사업, 상금
제외 키워드: 학술대회

## 동작
- GitHub Actions cron `*/10 * * * *`로 GitHub 서버(`ubuntu-latest`, 공개 저장소)에서 `notify.py` 실행
- `seen.json`(`seeded` 게시판 목록 + 알림/기록된 nttSn)과 비교; 게시판별로 처음 보면 조용히 기록만; 실행당 최대 10건 → 새 글이면 `https://ntfy.sh/<토픽>`에 POST (Title=게시판명, 본문=제목, Click=게시글 URL)
- `seen.json`을 레포에 커밋해 상태 유지
- seen.json 없으면(첫 실행) 현재 글 전부 기록만 하고 알림 안 보냄
- 토픽 이름은 GitHub Secret `NTFY_TOPIC` (추측 어려운 랜덤 문자열)

## 남은 위험
- GitHub 서버(해외)에서 학교 사이트 접속이 막힐 수 있음 → 공개 전환 후 첫 실행으로 확인
- GitHub cron은 수 분 지연될 수 있음
