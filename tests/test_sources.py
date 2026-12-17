import json
from pathlib import Path

import pytest

from collector import settings
from collector.sources import linkareer, superookie, wevity
from collector.sources.alio import AlioSource, build_posting as alio_build, parse_response
from collector.sources.base import SourceSkipped
from collector.sources.saramin import build_posting as saramin_build

FX = Path(__file__).parent / "fixtures"


def as_html(page_props: dict) -> str:
    return '<html><script id="__NEXT_DATA__" type="application/json">' + json.dumps(page_props, ensure_ascii=False) + "</script></html>"


LISTS = json.loads((FX / "linkareer_lists.json").read_text(encoding="utf-8"))
DETAILS = json.loads((FX / "linkareer_details.json").read_text(encoding="utf-8"))


class FakeResp:
    def __init__(self, text="", data=None):
        self.text = text
        self._data = data

    def json(self):
        return self._data


class FakeSession:
    """주소 조각 → 응답 을 미리 정해 둔 가짜 세션 (네트워크 없이 수집기 전체 흐름 시험)."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []
        self.count = 0

    def get(self, url, params=None, **kw):
        self.calls.append(url)
        for frag, resp in self.routes.items():
            if frag in url:
                return resp
        return FakeResp(as_html({"props": {"pageProps": {"__APOLLO_STATE__": {"ROOT_QUERY": {}}}}}))


# ── 링커리어 ─────────────────────────────────────────────

def test_linkareer_list_parsing():
    ap = linkareer.apollo_from_html(as_html(LISTS["intern"]))
    items, total = linkareer.parse_list(ap)
    assert total == 1049
    assert [a["id"] for a in items] == ["370541", "370531", "370528"]
    # '전체' 하위분류는 상위 분류 이름으로 바뀜
    assert items[2]["_categories"] == ["기획/경영", "마케팅/광고", "영업/CS"]
    assert items[1]["_categories"] == ["물류/유통", "물류/SCM관리"]


def test_linkareer_sector_mapping():
    ap = linkareer.apollo_from_html(as_html(LISTS["activity"]))
    items, _ = linkareer.parse_list(ap)
    sectors = {a["id"]: linkareer.sector_of(a) for a in items}
    assert sectors == {"370549": "activity", "370523": "activity", "370543": "education", "370518": "activity"}
    assert linkareer.sector_of({"activityTypeID": 5, "jobTypes": ["EXPERIENCED"]}) == "career"
    assert linkareer.sector_of({"activityTypeID": 5, "jobTypes": ["CONTRACT"]}) is None


def _posting(kind):
    ap = linkareer.apollo_from_html(as_html(LISTS[kind if kind != "activity_detail" else "activity"]))
    items, _ = linkareer.parse_list(ap)
    d = DETAILS[kind if kind != "activity_detail" else "activity"]
    dap = {**ap, **d["data"]["props"]["pageProps"]["__APOLLO_STATE__"]}
    a = next(x for x in items if x["id"] == d["id"])
    return linkareer.build_posting(a, dap, dap[f"Activity:{d['id']}"])


def test_linkareer_contest_detail():
    p = _posting("contest")
    assert p.sector == "contest"
    assert p.start == "2026-12-30" and p.end == "2027-01-03"
    assert p.target_text == "대학생" and p.targets == ["univ"]
    assert p.url == "https://linkareer.com/activity/370522"
    assert "design" in p.fields or "biz" in p.fields
    assert not p.partial


def test_linkareer_intern_detail():
    p = _posting("intern")
    assert p.sector == "intern"
    assert p.deadline_type == "asap" and p.end is None
    assert p.employment == "체험형 인턴"
    assert "학력무관" in p.target_text
    assert p.apply_url == ""  # 이메일 접수는 링크로 쓰지 않음
    assert "biz" in p.fields


def test_linkareer_new_recruit_detail():
    p = _posting("recruit_new")
    assert p.sector == "recruit"
    assert p.end == "2027-01-31"
    assert "졸업예정자 지원 가능" in p.target_text
    assert p.targets[0] == "grad"
    assert p.apply_url.startswith("https://www.lssc-trade.com")
    assert set(p.fields) & {"media", "marketing"}


def test_linkareer_activity_detail_extracts_target_and_body():
    p = _posting("activity_detail")
    assert p.sector == "activity"
    assert p.target_text.startswith("어린이 교육에 관심 있는 국내 대학생")
    assert "univ" in p.targets and "grad" in p.targets  # '졸업자 가능' 문구
    assert p.headcount == ""  # '00' 은 미정
    assert set(p.fields) & {"edu", "social"}
    assert "봉사활동시간" in p.reward


def test_linkareer_education_detail():
    p = _posting("education")
    assert p.sector == "education"
    assert p.headcount == "20명"
    assert "무료" in p.reward
    assert "data" in p.fields


def test_linkareer_collect_end_to_end(monkeypatch):
    monkeypatch.setattr(settings, "LINKAREER_PAGES", {"intern": 2, "contest": 1})
    routes = {
        "/list/intern?page=1": FakeResp(as_html(LISTS["intern"])),
        "/list/contest?page=1": FakeResp(as_html(LISTS["contest"])),
        "/activity/370541": FakeResp(as_html(DETAILS["intern"]["data"])),
        "/activity/370522": FakeResp(as_html(DETAILS["contest"]["data"])),
    }
    s = FakeSession(routes)
    out = linkareer.LinkareerSource().collect(s, {})
    ids = {p.id for p in out}
    assert ids == {"linkareer:370541", "linkareer:370531", "linkareer:370528", "linkareer:370522", "linkareer:370492", "linkareer:370450"}
    # 다음 실행: 이미 상세를 받은 공고는 다시 열지 않음
    prev = {p.id: p for p in out if not p.partial}
    s2 = FakeSession(routes)
    linkareer.LinkareerSource().collect(s2, prev)
    assert not any("/activity/370541" in u for u in s2.calls)


# ── 위비티 ───────────────────────────────────────────────

def test_wevity_list():
    items = wevity.parse_list((FX / "wevity_list.html").read_text(encoding="utf-8"))
    assert [i["ix"] for i in items] == ["112688", "112682", "112343", "111899"]
    assert items[0]["title"] == "그루터기 학습멘토링 같이에듀 7기 대학생 멘토 모집"
    assert "대외활동/서포터즈" in items[0]["tags"]
    assert items[2]["dday"] == 3 and items[2]["status"] == "마감임박"


def test_wevity_detail_and_posting():
    items = wevity.parse_list((FX / "wevity_list.html").read_text(encoding="utf-8"))
    d = wevity.parse_detail((FX / "wevity_detail.html").read_text(encoding="utf-8"))
    assert d["info"]["접수기간"]["text"] == "2026-12-03 ~ 2026-12-28"
    p = wevity.build_posting(items[0], d, "all")
    assert p.sector == "activity"
    assert (p.start, p.end) == ("2026-12-03", "2026-12-28")
    assert p.target_text.startswith("전국 4년제 이상 대학 재학생")
    assert p.headcount == ""  # '000명' 자리표시
    assert p.apply_url == "https://www.withedumentor.or.kr/"
    assert p.org == "청소년그루터기재단 / 아이들과미래재단"
    assert p.fields[0] == "edu"
    assert p.targets == ["univ"]


def test_wevity_sector_rules():
    assert wevity.decide_sector("대국민 AI 영상 공모전", ["대외활동/서포터즈"], "activity") == "contest"
    assert wevity.decide_sector("OO 대학생 서포터즈 3기 모집", ["대외활동/서포터즈"], "all") == "activity"
    assert wevity.decide_sector("데이터 분석 부트캠프 교육생 모집", [], "career") == "education"


def test_wevity_partial_uses_dday():
    items = wevity.parse_list((FX / "wevity_list.html").read_text(encoding="utf-8"))
    p = wevity.build_posting(items[2], None, "all")
    assert p.partial and p.end is not None and p.sector == "contest"


# ── 잡알리오 (공식 API 응답 형식으로 만든 예시) ───────────

ALIO_ROW = {
    "recrutPblntSn": "289001", "instNm": "한국전력공사", "recrutPbancTtl": "2026년 하반기 체험형 청년인턴 채용(사무·전기)",
    "pbancBgngYmd": "20261201", "pbancEndYmd": "20261219", "recrutSe": "R2010", "recrutSeNm": "신입",
    "hireTypeLst": "R1060", "hireTypeNmLst": "청년인턴(체험형)", "recrutNope": 120,
    "ncsCdNmLst": "경영.회계.사무,전기.전자", "workRgnNmLst": "전남,서울", "acbgCondNmLst": "학력무관",
    "aplyQlfcCn": "○ 지원자격\n- 공고일 기준 만 34세 이하 미취업자\n- 졸업예정자 지원 가능", "srcUrl": "https://recruit.kepco.co.kr", "ongoingYn": "Y",
}


def test_alio_posting():
    rows, total = parse_response({"resultCode": 200, "resultMsg": "성공", "totalCount": 1, "result": [ALIO_ROW]})
    assert total == 1
    p = alio_build(rows[0])
    assert p.sector == "intern" and p.headcount == "120명"
    assert (p.start, p.end) == ("2026-12-01", "2026-12-19")
    assert p.url == "https://job.alio.go.kr/recruitview.do?idx=289001"
    assert "학력무관" in p.target_text and "grad" in p.targets
    assert {"elec", "biz"} & set(p.fields)


def test_alio_experienced_goes_to_career_sector():
    row = dict(ALIO_ROW, recrutSe="R2020", recrutSeNm="경력", hireTypeLst="R1010", hireTypeNmLst="정규직", recrutPbancTtl="2026년 경력직(회계) 채용")
    p = alio_build(row)
    assert p.sector == "career" and p.targets[0] == "career"
    assert p.employment == "경력 · 정규직"
    both = alio_build(dict(row, recrutSe="R2030", recrutSeNm="신입+경력"))
    assert both.sector == "recruit" and {"grad", "career"} <= set(both.targets)


def test_alio_without_key_is_skipped(monkeypatch):
    monkeypatch.delenv("DATA_GO_KR_KEY", raising=False)
    with pytest.raises(SourceSkipped):
        AlioSource().collect(FakeSession({}), {})


def test_alio_error_response():
    with pytest.raises(RuntimeError):
        parse_response({"resultCode": "30", "resultMsg": "SERVICE_KEY_IS_NOT_REGISTERED_ERROR"})


# ── 사람인 (공식 API 응답 형식으로 만든 예시) ─────────────

def test_saramin_posting():
    job = {
        "url": "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=1", "id": "1", "active": 1,
        "company": {"detail": {"name": "(주)예시회계법인"}},
        "position": {"title": "2027 신입 회계사 공개채용", "job-type": {"code": "1", "name": "정규직"},
                     "experience-level": {"code": 1, "name": "신입"}, "required-education-level": {"code": "3", "name": "대학교졸업(4년)이상"},
                     "job-mid-code": {"code": "2", "name": "회계·세무·재무"}, "location": {"name": "서울 &gt; 강남구"}},
        "opening-timestamp": "1796828400", "expiration-timestamp": "1798988399", "close-type": {"code": "1", "name": "접수마감일"},
    }
    p = saramin_build(job, "recruit")
    assert p.sector == "recruit" and p.org == "(주)예시회계법인"
    assert p.fields[0] == "accounting"
    assert p.region == "서울 > 강남구"
    assert p.end == "2027-01-03"


# ── 링커리어 경력 공고 ──────────────────────────────────

def test_linkareer_experienced_posting():
    a = {"id": "1", "activityTypeID": 5, "jobTypes": ["EXPERIENCED"], "title": "[OO은행] 리스크관리 경력직 채용", "organizationName": "OO은행",
         "recruitType": "NORMAL", "recruitCloseAt": 1798988399999, "_categories": ["금융"]}
    p = linkareer.build_posting(a, {}, None)
    assert p.sector == "career" and p.targets == ["career"] and p.target_text == "경력"
    assert "finance" in p.fields


# ── 슈퍼루키 ─────────────────────────────────────────────

def test_superookie_sitemap_recent_only():
    xml = (FX / "superookie_sitemap.xml").read_text(encoding="utf-8")
    ids = [i for i, _ in superookie.parse_sitemap(xml, "2026-11-20")]
    assert ids == ["6b1a5e73e41de4653f09e883", "6b1a5e11cee8d2199d0d4ba2"]


def test_superookie_detail():
    d = superookie.parse_detail((FX / "superookie_detail.html").read_text(encoding="utf-8"))
    assert d["badge"] == "대외활동" and d["org"] == "국제청년센터"
    assert "Campus Recruiting" not in str(d["sections"])  # 옆 추천 공고 제목은 무시
    p = superookie.build_posting("6b1a5e73e41de4653f09e883", d)
    assert p.sector == "activity" and p.end == "2026-12-30"
    assert p.target_text.startswith("어린이 교육에 관심 있는 국내 대학생")
    assert p.targets == ["univ", "grad"]  # '어린이'는 활동 대상일 뿐, 청소년 공고가 아님
    assert p.headcount == "" and p.reward == "1365봉사증"
    assert p.apply_url == "https://buly.kr/3CNU4x1"


def test_superookie_collect(monkeypatch):
    monkeypatch.setattr(superookie, "today_kst", lambda: "2026-12-10")
    detail = (FX / "superookie_detail.html").read_text(encoding="utf-8")
    s = FakeSession({"sitemap-activities.xml": FakeResp((FX / "superookie_sitemap.xml").read_text(encoding="utf-8")),
                     "/activities/": FakeResp(detail)})
    out = superookie.SuperookieSource().collect(s, {})
    assert len(out) == 2 and all(p.last_seen == "2026-12-10" for p in out)
    s2 = FakeSession(s.routes)
    superookie.SuperookieSource().collect(s2, {p.id: p for p in out})
    assert not any("/activities/" in u for u in s2.calls)


def test_wevity_drops_youth_only():
    items = wevity.parse_list((FX / "wevity_list.html").read_text(encoding="utf-8"))
    d = wevity.parse_detail((FX / "wevity_detail.html").read_text(encoding="utf-8"))
    d["info"]["응모대상"] = {"text": "청소년", "href": ""}
    d["body"] = ""
    assert wevity.build_posting(items[1], d, "all") is None


def test_alio_falls_back_to_http(monkeypatch):
    from collector.http import FetchError
    from collector.sources import alio
    monkeypatch.setenv("DATA_GO_KR_KEY", "dummy")
    data = {"resultCode": 200, "totalCount": 1, "result": [ALIO_ROW]}

    class S:
        calls = []
        def get(self, url, **kw):
            self.calls.append(url)
            if url.startswith("https://"):
                raise FetchError("connect timeout")
            return FakeResp(data=data)

    s = S()
    out = alio.AlioSource().collect(s, {})
    assert len(out) == 1 and s.calls[0].startswith("https://") and s.calls[1].startswith("http://")


# ── 자소설닷컴 ──
def _jss_page(obj):
    nd = {"props": {"pageProps": {"employmentCompanyId": obj["id"] if obj else None, "initialEmploymentCompany": obj}}, "page": "/desktop/recruit/[slug]"}
    return '<html><head><script id="__NEXT_DATA__" type="application/json">' + json.dumps(nd, ensure_ascii=False) + "</script></head></html>"


def test_jasoseol_sitemap_and_postings():
    from collector.sources import jasoseol
    xml = (FX / "jasoseol_sitemap.xml").read_text(encoding="utf-8")
    entries = jasoseol.parse_sitemap(xml, "2026-11-01")
    assert [e[0] for e in entries] == ["107699", "107695", "107690", "107689", "107620"]   # /career/ 중복·오래된 것 제외
    det = json.loads((FX / "jasoseol_details.json").read_text(encoding="utf-8"))
    today = "2026-12-17"
    p = jasoseol.build_posting(jasoseol.parse_detail(_jss_page(det["107690"])), today)
    assert p.sector == "recruit" and p.org == "에어리퀴드코리아" and p.org_type == "대기업"
    assert p.title.startswith("[에어리퀴드코리아]") and p.start == "2026-12-17" and p.end == "2026-12-31"
    assert "grad" in p.targets and p.employment == "신입" and p.apply_url.startswith("https://docs.google.com")
    c = jasoseol.build_posting(det["107695"], today)
    assert c.sector == "career" and c.targets == ["career"] and "construction" in c.fields
    i = jasoseol.build_posting(det["107689"], today)
    assert i.sector == "intern" and "grad" in i.targets
    mixed = jasoseol.build_posting(det["107620"], today)    # 신입/경력 섞임, 오늘 마감
    assert mixed.sector == "recruit" and {"grad", "career"} <= set(mixed.targets)
    assert jasoseol.build_posting(det["107400"], today) is None   # 마감 지난 교육
    assert jasoseol.parse_detail(_jss_page(None)) is None         # 삭제된 공고


def test_jasoseol_does_not_reopen_seen(monkeypatch):
    from collector import settings
    from collector.sources import jasoseol
    xml = (FX / "jasoseol_sitemap.xml").read_text(encoding="utf-8")
    det = json.loads((FX / "jasoseol_details.json").read_text(encoding="utf-8"))
    det["107699"] = dict(det["107620"], id=107699, end_time="2026-12-01T23:59:00.000+09:00")  # 이미 마감

    class S:
        calls = []

        def get(self, url, **kw):
            S.calls.append(url)
            class R: pass
            r = R()
            r.text = xml if url.endswith(".xml") else _jss_page(det.get(url.rsplit("/", 1)[1]))
            return r

    monkeypatch.setattr(jasoseol, "today_kst", lambda: "2026-12-17")
    monkeypatch.setattr(settings, "JASOSEOL_RECENT_DAYS", 60)
    src = jasoseol.JasoseolSource()
    first = src.collect(S(), {})
    assert {p.id for p in first} == {"jasoseol:107695", "jasoseol:107690", "jasoseol:107689", "jasoseol:107620"}
    opened = len(S.calls)
    prev = {p.id: p for p in first}
    again = jasoseol.JasoseolSource()
    again.state = src.state
    second = again.collect(S(), prev)
    assert len(S.calls) == opened + 1            # 사이트맵만 다시 받고 상세는 하나도 안 엶 (마감된 107699 포함)
    assert {p.id for p in second} == {p.id for p in first}
