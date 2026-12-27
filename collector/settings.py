"""수집 설정. 숫자를 바꾸면 한 번에 모으는 양과 속도가 달라집니다."""
import os

# 사이트에 자기소개를 하는 User-Agent. 저장소 주소를 넣어 두면 운영자가 연락할 수 있습니다.
REPO_URL = os.environ.get("GITHUB_SERVER_URL", "https://github.com") + "/" + os.environ.get("GITHUB_REPOSITORY", "jobfit")
USER_AGENT = f"JobfitBot/1.0 (+{REPO_URL}; personal non-commercial job board)"

# 같은 사이트에 연속 요청할 때 최소 간격(초)
REQUEST_DELAY_SEC = float(os.environ.get("REQUEST_DELAY_SEC", "1.0"))

# ── 링커리어 (키 필요 없음) ──
# 목록 1쪽 = 20건. 최신순이라 앞쪽만 봐도 새 공고는 다 잡힙니다.
LINKAREER_PAGES = {
    "recruit": 10,    # 신입 채용
    "career": 8,      # 경력 채용 (이직 준비용)
    "intern": 10,     # 인턴
    "contest": 8,     # 공모전
    "activity": 10,   # 대외활동(+동아리)
    "education": 5,   # 교육
}
# 한 번 실행할 때 새로 열어볼 상세 페이지 최대 개수 (나머지는 다음 실행 때)
LINKAREER_MAX_DETAILS = int(os.environ.get("LINKAREER_MAX_DETAILS", "300"))

# ── 슈퍼루키 (키 필요 없음) — 사이트맵에서 최근 수정된 대외활동·공모전·교육만 ──
SUPEROOKIE_RECENT_DAYS = 21
SUPEROOKIE_MAX_DETAILS = int(os.environ.get("SUPEROOKIE_MAX_DETAILS", "150"))

# ── 자소설닷컴 (키 필요 없음) — 사이트맵에서 최근 수정된 채용 공고만 ──
JASOSEOL_RECENT_DAYS = 60
JASOSEOL_MAX_DETAILS = int(os.environ.get("JASOSEOL_MAX_DETAILS", "250"))

# ── 위비티 (키 필요 없음) ──
WEVITY_LISTS = {
    # (분야 코드, 쪽 수). None = 전체 공모전
    "all": (None, 6),
    "activity": (27, 4),   # 대외활동/서포터즈
    "volunteer": (89, 2),  # 봉사활동
    "career": (88, 2),     # 취업/창업
}
WEVITY_MAX_DETAILS = int(os.environ.get("WEVITY_MAX_DETAILS", "150"))

# ── 잡알리오 (공공데이터포털 키 필요: DATA_GO_KR_KEY) ──
ALIO_MAX_PAGES = 10  # 1쪽 = 100건

# ── 나라일터 (공공데이터포털 키: DATA_GO_KR_KEY 또는 NARAIL_KEY) ──
NARAIL_REG_DAYS = 60   # 최근 며칠 안에 등록된 공고를 받을지
NARAIL_MAX_PAGES = 70  # 1쪽 = 100건. 정렬이 날짜순이 아니라 전부 읽어야 함 (2026-12 기준 약 52쪽)

# ── 잡아바 (경기데이터드림 키: GG_API_KEY) ──
JOBABA_PAGE_SIZE = 1000
JOBABA_PUBLIC_MAX_PAGES = 5
JOBABA_PRIVATE_MAX_PAGES = 20   # 민간 공고는 끝쪽부터 최대 이만큼

# ── 사람인 (사람인 오픈API 키 필요: SARAMIN_ACCESS_KEY) ──
SARAMIN_MAX_PAGES = 3  # 1쪽 = 110건

# 상시/채용시 마감 공고가 목록에서 사라진 뒤 며칠 더 보여줄지
KEEP_UNSEEN_DAYS = 10
