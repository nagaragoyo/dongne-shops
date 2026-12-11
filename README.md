# 동네 가게 소식

서울 동네별로 새로 문 연 가게와 문 닫은 가게를 보여주는 정적 사이트입니다.
행정안전부 지방행정 인허가 데이터(공공데이터포털)를 매일 받아서 페이지를 다시 만듭니다.

## 구조
```
scripts/fetch_shops.py   공공데이터포털 4개 API에서 서울 개업·폐업 수집 (좌표 변환에 pyproj 사용)
scripts/build_site.py    서울·구·동 페이지, 자동 해설, sitemap 생성
scripts/make_sample.py   미리보기용 샘플 데이터 (가게 이름이 모두 "샘플"로 시작)
data/shops/*.json        업종별 가게 누적 데이터
data/state.json          수집 진행 상태 (처음 전체 받기는 여러 날에 나눠 진행)
seoul/<구>/<동>.html      자동 생성 페이지
.github/workflows/update.yml   하루 2번 자동 실행
```

## 다루는 데이터 (공공데이터포털 활용신청 완료, 개발계정)
| 업종 | API | 주소 |
|---|---|---|
| 음식점 | 행정안전부_식품_일반음식점 조회서비스 | apis.data.go.kr/1741000/general_restaurants |
| 카페·간편식 | 행정안전부_식품_휴게음식점 조회서비스 | apis.data.go.kr/1741000/rest_cafes |
| 빵집 | 행정안전부_식품_제과점영업 조회서비스 | apis.data.go.kr/1741000/bakeries |
| 미용실·뷰티 | 행정안전부_생활_미용업 조회서비스 | apis.data.go.kr/1741000/beauty_salons |

- 개발계정은 API마다 하루 500회. 스크립트는 실행 1회당 업종별 220회만 쓰고, 못 받은 건 다음 실행에서 이어 받습니다.
- 처음에는 2025-01-01 이후 개업한 가게, 같은 기간에 폐업한 가게를 모두 받고, 그다음부터는 매일 바뀐 것만 받습니다.
- 폐업 단계는 영업상태코드 `03`을 폐업으로 가정합니다. 첫 실행 로그에서 폐업 건수가 0이면 이 코드를 확인하세요.
- 트래픽이 모자라면 공공데이터포털에 활용사례를 등록하고 운영계정으로 전환하면 한도를 늘릴 수 있습니다.

## 설정
1. 저장소 Settings → Secrets and variables → Actions → **Secrets**: `DATA_GO_KR_KEY` = 공공데이터포털 일반 인증키(Decoding)
2. 같은 화면 **Variables**: `SITE_URL` = 사이트 주소 (예: https://dongne.pages.dev)
3. Actions 탭 → "동네 가게 데이터 갱신" → Run workflow

## 로컬 확인
```bash
python3 scripts/make_sample.py && python3 scripts/build_site.py
python3 -m http.server 8000
```

## 주의
- 인허가일·폐업일은 실제 개업일·마지막 영업일과 다를 수 있습니다.
- 통신판매업처럼 집 주소가 드러날 수 있는 업종은 다루지 않습니다.
- 방문자 위치 기능("내 주변")은 넣지 않았습니다. 넣으려면 위치정보법상 신고 대상인지 먼저 확인하세요.
