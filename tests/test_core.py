from collector import store
from collector.classify import classify_fields, classify_targets
from collector.model import Posting
from collector.textutil import extract_headcount, extract_target, html_to_text, normalize_headcount, norm_title, ymd


def test_fields_from_title_and_categories():
    assert classify_fields("[삼정KPMG] 2027 신입 회계사 채용", ["재무/회계/세무"])[0] == "accounting"
    assert "elec" in classify_fields("SK하이닉스 반도체 공정 엔지니어 인턴")
    assert classify_fields("대학생 기자단 모집") == ["media"]
    assert classify_fields("아무 단서 없는 제목") == ["etc"]
    # 영문 약어는 단어 경계로만: 'MAIL' 안의 'AI' 는 무시
    assert "data" not in classify_fields("E-MAIL 마케팅 서포터즈")
    # '웹툰'·'사업개발'·'연구개발' 은 IT·개발이 아님
    assert "dev" not in classify_fields("웹툰 캐릭터 네이밍 공모전")
    assert "dev" not in classify_fields("해외 사업개발 인턴")
    assert "dev" in classify_fields("웹 프론트엔드 개발 인턴")


def test_weak_tags_dont_override_title():
    f = classify_fields("그루터기 학습멘토링 대학생 멘토 모집", weak_tags=["광고/마케팅", "예체능/미술/음악", "봉사활동"])
    assert f == ["edu"]


def test_targets():
    assert classify_targets("전국 4년제 대학 재학생, 휴학생") == ["univ"]
    assert classify_targets("만 34세 이하 미취업자, 졸업예정자 가능") == ["grad"]
    assert classify_targets("", labels=["대상 제한 없음"]) == ["anyone"]
    assert classify_targets("제한없음") == ["anyone"]
    assert set(classify_targets("대학생 및 직장인")) == {"univ", "career"}
    assert "career" in classify_targets("경력 3년 이상, 이직 희망자 환영")
    assert set(classify_targets("", labels=["직장인/일반인"])) == {"career", "grad"}


def test_youth_only_is_dropped():
    from collector.classify import drop_youth, is_youth_only
    assert is_youth_only(classify_targets("전국 중·고등학생", labels=["청소년"]))
    mixed = classify_targets("어린이 교육에 관심 있는 대학생")
    assert not is_youth_only(mixed) and drop_youth(mixed) == ["univ"]


def test_extract_target_and_headcount():
    body = "■ 모집 대상\n- 전국 대학생 및 대학원생\n■ 모집 인원\n- 30명 내외\n"
    assert extract_target(body) == "전국 대학생 및 대학원생"
    assert extract_headcount(body) == "30명 내외"
    assert extract_headcount("* 모집인원: 총 50명") == "총 50명"
    assert extract_headcount("모집대상: 대학생 15명") == "15명"
    assert extract_headcount("■ 모집 인원 : 00명") == ""
    assert extract_target("[지원자격] 졸업예정자 또는 기졸업자") == "졸업예정자 또는 기졸업자"


def test_helpers():
    assert normalize_headcount("00") == "" and normalize_headcount("12") == "12명"
    assert ymd("20261228") == "2026-12-28" and ymd("2026.1.5") == "2026-01-05" and ymd("") is None
    assert norm_title("[삼성] 2027 상반기 공채!") == norm_title("상반기 공채")
    assert html_to_text("<p>a&nbsp;b</p><p>c</p>") == "a b\nc"


def P(**kw):
    base = dict(id="x:1", source="linkareer", sector="contest", title="t", end="2026-12-31", last_seen="2026-12-10")
    base.update(kw)
    return Posting(**base)


def test_merge_keeps_failed_source_and_drops_expired():
    today = "2026-12-10"
    prev = {
        "wevity:1": P(id="wevity:1", source="wevity", end="2026-12-20"),
        "wevity:2": P(id="wevity:2", source="wevity", end="2026-12-01"),  # 마감 지남
        "linkareer:9": P(id="linkareer:9", end="2026-12-31", first_seen="2026-11-01"),
        "linkareer:8": P(id="linkareer:8", deadline_type="always", end=None, last_seen="2026-11-01"),  # 오래 안 보임
    }
    fresh = {"linkareer": [P(id="linkareer:9", title="새 제목", end="2026-12-31")]}
    out = {p.id: p for p in store.merge(prev, fresh, {"wevity"}, today)}
    assert set(out) == {"wevity:1", "linkareer:9"}
    assert out["linkareer:9"].first_seen == "2026-11-01" and out["linkareer:9"].title == "새 제목"


def test_dedupe_across_sources_fills_gaps():
    a = P(id="linkareer:1", title="[한국벤처투자] 스타트업에 날개를 대국민 AI 영상 공모전", end="2026-12-29", target_text="누구나")
    b = P(id="wevity:5", source="wevity", title="한국벤처투자 스타트업에 날개를 대국민 AI 영상 공모전", end="2026-12-29", headcount="10팀", reward="총 상금 1,000만원")
    c = P(id="wevity:6", source="wevity", title="전혀 다른 공모전", end="2026-12-29")
    # 사이트마다 마감일이 하루 어긋나도 같은 공고로 봄
    d = P(id="superookie:x", source="superookie", title="[한국벤처투자] 스타트업에 날개를 대국민 AI 영상 공모전", end="2026-12-28")
    out = store.dedupe([a, b, c, d])
    assert len(out) == 2
    kept = next(p for p in out if p.id != "wevity:6")
    assert kept.headcount == "10팀" and kept.target_text == "누구나"


def test_only_keeps_other_source_status(tmp_path):
    """--only 로 일부 출처만 돌려도 나머지 출처의 수집 상태와 공고는 그대로 남아야 함"""
    import json
    from collector.__main__ import main
    prev = {"meta": {"sources": {
        "alio": {"state": "ok", "count": 400, "at": "2026-12-16T07:12+09:00", "last_ok": "2026-12-16T07:12+09:00"},
        "linkareer": {"state": "ok", "count": 900},
    }}, "postings": [
        {"id": "alio:1", "source": "alio", "sector": "recruit", "title": "공기업 신입", "end": "2099-01-01"},
        {"id": "linkareer:1", "source": "linkareer", "sector": "activity", "title": "서포터즈", "end": "2099-01-01"},
    ]}
    (tmp_path / "postings.json").write_text(json.dumps(prev), encoding="utf-8")
    assert main(["--out", str(tmp_path), "--only", "nothing"]) == 0
    data = json.loads((tmp_path / "postings.json").read_text(encoding="utf-8"))
    st = data["meta"]["sources"]
    assert st["alio"]["count"] == 400
    assert "linkareer" not in st   # 목록에서 뺀 출처는 상태에서도 사라짐
    assert [p["id"] for p in data["postings"]] == ["alio:1"]   # 그 출처의 지난 공고도 사라짐


def test_dedupe_checks_org_and_merges_reposts():
    # 다른 회사의 똑같은 제목은 합치지 않음
    a = P(id="linkareer:1", sector="recruit", org="케이티피앤엠", title="[kt p&m] 2027년 상반기 신입사원 채용", end="2026-12-21")
    b = P(id="alio:1", source="alio", sector="recruit", org="대원강업", title="[대원강업] 2027년 상반기 신입사원 채용", end="2026-12-21")
    # 같은 기관의 다른 지점도 합치지 않음
    c = P(id="alio:2", source="alio", sector="recruit", org="근로복지공단", title="[대구병원] 공무직 채용", end="2026-12-28")
    d = P(id="alio:3", source="alio", sector="recruit", org="근로복지공단", title="[안산병원] 공무직 채용", end="2026-12-28")
    # 같은 출처에 똑같이 두 번 올라온 공고는 하나로
    e = P(id="alio:4", source="alio", sector="recruit", org="경상국립대학교병원", title="[창원경상국립대학교병원] 약무직 채용 공고", end="2026-12-31")
    f = P(id="alio:5", source="alio", sector="recruit", org="경상국립대학교병원", title="[창원경상국립대학교병원] 약무직 채용 공고", end="2026-12-31")
    # 기관·제목이 같으면 출처마다 마감일이 며칠 달라도 하나로 (마감 연장 등)
    g = P(id="linkareer:9", org="세종사이버대학교", title="2027년 부동산경매 낙찰가 맞추기 전국경연대회", end="2027-01-04")
    h = P(id="wevity:9", source="wevity", org="세종사이버대학교 자산관리학과", title="2027년 부동산경매 낙찰가 맞추기 전국경연대회", end="2027-01-14")
    out = store.dedupe([a, b, c, d, e, f, g, h])
    ids = {p.id for p in out}
    assert {"linkareer:1", "alio:1", "alio:2", "alio:3"} <= ids
    assert len(ids & {"alio:4", "alio:5"}) == 1
    assert len(ids & {"linkareer:9", "wevity:9"}) == 1
    assert len(out) == 6


def test_redact_hides_all_api_keys():
    from collector.http import redact
    msg = ("https://openapi.gg.go.kr/JobFndtnPublJob?KEY=abc123def&Type=json 실패; "
           "http://apis.data.go.kr/x?serviceKey=SECRET%2B1&pageNo=1; https://oapi.saramin.co.kr/job-search?access-key=zzz")
    out = redact(msg)
    assert "abc123def" not in out and "SECRET" not in out and "zzz" not in out
    assert "KEY=***" in out and "Type=json" in out and "pageNo=1" in out
