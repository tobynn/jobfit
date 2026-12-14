# ✅ 잡핏 (jobfit)

**취준생과 이직을 준비하는 직장인**을 위해 공채·인턴·경력·공모전·대외활동·교육 공고를 **매일 자동으로 모아서**, 고른 **섹터 · 관심분야 · 대상**에 맞춰 추천해 주는 정적 웹사이트입니다.
서버 없이 **GitHub Actions(수집) + GitHub Pages(화면)** 만으로 돌아갑니다.

![화면](docs/screenshot.png)

- **섹터**: 공채·신입 / 인턴 / 경력·이직 / 공모전 / 대외활동 / 교육·부트캠프
- **관심분야 21개**: 경영·기획, 회계·세무, 인사, 법무·행정, 재무·금융, 마케팅, 영업, 무역·물류, IT·개발, 데이터·AI, 디자인, 미디어·콘텐츠, 기계, 전기·전자·반도체, 화학·소재·에너지, 건설·토목, 생산·품질, 연구·R&D, 의료·바이오, 교육, 사회공헌
- **대상**: 취준생 / 이직 준비 직장인 / 대학(원)생 / 누구나 — 청소년·어린이 대상 공고는 수집 단계에서 뺍니다
- 카드마다 **모집기간(D-day) · 모집대상 · 모집인원 · 원문 링크 · 접수 링크**, 공모전은 상금·혜택까지
- 추천순·마감임박순·최신순 정렬, 이번 주 마감, 공고 저장(브라우저), 구글 캘린더에 마감일 추가, 조건 링크 공유

## 공고 출처

| 출처 | 공고 | 방식 | 키 |
|---|---|---|---|
| 링커리어 | 신입·인턴·경력·공모전·대외활동·교육 | 공개 페이지 (robots.txt 허용) | 필요 없음 |
| 슈퍼루키 | 대외활동·공모전·교육 | 공개 페이지 + 사이트맵 (robots.txt 허용) | 필요 없음 |
| 위비티 | 공모전·대외활동 | 공개 페이지 (robots.txt 허용) | 필요 없음 |
| 잡알리오 | 공공기관 신입·청년인턴·경력 | 공공데이터포털 공식 API | `DATA_GO_KR_KEY` (즉시 발급) |
| 사람인 | 민간 신입·인턴·경력 | 사람인 공식 API | `SARAMIN_ACCESS_KEY` (승인 1~3일) |

키가 없어도 링커리어·슈퍼루키·위비티만으로 바로 돌아가고, 키를 넣으면 출처가 자동으로 늘어납니다.
슈퍼루키 '채용' 목록은 로그인 토큰이 필요한 내부 API로만 열려서 수집하지 않습니다.

---

## 🚀 배포하기 (처음 한 번, 10분)

1. **저장소 만들기** — GitHub에서 `New repository` → 이름 `jobfit` → **Public** → Create.
2. **파일 올리기** — 이 폴더 전체를 올립니다.
   - 터미널: 
     ```bash
     cd jobfit
     git init && git add . && git commit -m "first commit"
     git branch -M main
     git remote add origin https://github.com/<내아이디>/jobfit.git
     git push -u origin main
     ```
   - 웹으로 올릴 때: `Add file → Upload files` 에 폴더 내용을 끌어다 놓습니다.
     ⚠️ 숨김 폴더인 `.github` 가 빠지기 쉬워요. 빠졌다면 `Add file → Create new file` 에서 파일 이름을
     `.github/workflows/update.yml` 로 적고 내용을 붙여 넣으세요.
3. **Pages 켜기** — 저장소 `Settings → Pages → Build and deployment → Source` 를 **GitHub Actions** 로 바꿉니다.
4. **첫 수집 실행** — `Actions` 탭 → `공고 수집 및 배포` → `Run workflow`. 5~10분 뒤 초록불이 켜지면 끝.
5. **접속** — `https://<내아이디>.github.io/jobfit/`

이후로는 **매일 07:12, 19:12(한국 시간)** 에 자동으로 새 공고를 모아 다시 배포합니다.

### (선택) 공공기관 공고 추가 — 공공데이터포털 키

1. [공공데이터포털](https://www.data.go.kr) 로그인 → 「재정경제부_공공기관 채용정보 조회서비스」(데이터 번호 15125273) 검색 → **활용신청** (개발계정은 자동 승인)
2. 마이페이지 → 개발계정 → **일반 인증키(Decoding)** 복사
3. 저장소 `Settings → Secrets and variables → Actions → New repository secret`
   - Name: `DATA_GO_KR_KEY` / Secret: 복사한 키
4. Actions 에서 `Run workflow` 다시 실행

### (선택) 민간 기업 공고 추가 — 사람인 API 키

1. [사람인 오픈API](https://oapi.saramin.co.kr) 에서 이용 신청 → 승인 메일 대기
2. 받은 access-key 를 같은 방법으로 Secret `SARAMIN_ACCESS_KEY` 에 등록

> 키는 Secret 에만 넣으세요. 코드나 README 에 붙여 넣으면 공개 저장소에 그대로 노출됩니다.

---

## 💻 내 컴퓨터에서 돌려 보기

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q                                   # 테스트 (네트워크 없이)
python -m collector --out site/data                   # 실제 수집 (5~10분)
python -m http.server -d site 8000                    # http://localhost:8000 에서 확인
```

특정 출처만: `python -m collector --only linkareer,wevity`
공공기관 포함: `DATA_GO_KR_KEY=발급키 python -m collector`

## 🗂 구조

```
collector/                 # 수집기 (Python)
  taxonomy.py              # 섹터·관심분야·대상 목록과 분류 키워드  ← 분야 추가/수정은 여기서
  classify.py              # 키워드 점수로 분야·대상 자동 분류
  textutil.py              # 본문에서 '모집대상', '모집인원' 뽑기
  sources/                 # 출처별 수집 (linkareer, superookie, wevity, alio, saramin)
  store.py                 # 지난 결과와 합치기, 마감 공고 제거, 출처 간 중복 합치기
  settings.py              # 쪽 수·요청 간격 등 설정
site/                      # GitHub Pages 로 나가는 화면
  index.html, about.html, assets/app.js, assets/style.css
  data/postings.json       # 수집 결과 (Actions 가 자동 갱신)
  data/taxonomy.json       # 화면용 분류표 (자동 생성)
.github/workflows/update.yml   # 하루 2번 수집 → 커밋 → 배포
tests/                     # 실제 페이지 구조로 만든 테스트 데이터와 테스트
```

### 분류 고치기

`collector/taxonomy.py` 의 `FIELDS` 에서 키워드를 추가·삭제하면 됩니다. 예를 들어 '보험계리'를 재무·금융에 넣고 싶으면
`"kw": [..., "보험계리"]` 를 추가하고 커밋하면 다음 수집부터 반영됩니다.
점수 규칙: 제목 3점 · 출처의 정식 분류 2점 · 느슨한 태그 1점 → 2점 이상인 분야를 최대 3개.

## 🤝 수집 원칙

- 각 사이트 `robots.txt` 를 확인하고 허용된 페이지만 엽니다. 요청 사이 최소 1초 간격, 하루 2번.
- 이미 받은 공고의 상세 페이지는 다시 열지 않습니다.
- 본문을 복사하지 않고 제목·기간·대상·인원 같은 **요약 정보만** 저장하며, 모든 카드는 **원문으로 연결**됩니다.
- 비상업적 개인 프로젝트입니다. 출처 사이트 운영자가 요청하면 즉시 해당 출처를 끕니다 (`collector/sources/__init__.py` 의 `ALL` 에서 빼기).

## 🔧 문제 해결

| 증상 | 확인할 것 |
|---|---|
| 사이트가 404 | `Settings → Pages` Source 가 **GitHub Actions** 인지, Actions 첫 실행이 끝났는지 |
| 화면에 "아직 모은 공고가 없어요" | Actions 실행 로그의 `공고 수집` 단계. 화면 맨 아래 **수집 상태**에도 출처별 결과가 나옵니다 |
| 특정 출처만 계속 실패 | 사이트 구조가 바뀌었거나 해외(GitHub 서버) 접속을 막았을 수 있어요. 내 컴퓨터에서 `python -m collector` 로 돌려 `site/data` 를 커밋해도 됩니다 |
| 잡알리오 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR` | 활용신청 직후엔 키가 퍼지는 데 1시간쯤 걸려요. **Decoding** 키인지도 확인 |
| 예약 실행이 멈춤 | 저장소에 60일간 커밋이 없으면 GitHub가 예약 실행을 끕니다. Actions 탭에서 다시 켜 주세요 |

## 라이선스

MIT. 공고 내용의 권리는 각 출처와 게시 기관에 있습니다.
