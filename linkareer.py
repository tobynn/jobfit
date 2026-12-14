"""링커리어 (linkareer.com) — 공채·인턴·공모전·대외활동·교육을 모두 다루는 대학생 커리어 플랫폼.

목록/상세 페이지에 서버가 미리 넣어 둔 데이터(__NEXT_DATA__)를 읽습니다.
robots.txt 가 목록·상세 페이지 수집을 허용하며, 요청 간격을 두고 새 공고의 상세만 엽니다.
"""
from __future__ import annotations

import json
import logging
import re

from .. import settings
from ..classify import classify_fields, classify_targets, drop_youth, is_youth_only
from ..model import Posting
from ..textutil import clean, extract_headcount, extract_target, html_to_text, ms_to_date, normalize_headcount, today_kst
from .base import Source

log = logging.getLogger(__name__)

BASE = "https://linkareer.com"
LIST_PATHS = {
    "recruit": "/list/recruit?filterBy_activityTypeID=5&filterBy_jobTypes=NEW&filterBy_status=OPEN&orderBy_direction=DESC&orderBy_field=RECENT&page={page}",
    "career": "/list/recruit?filterBy_activityTypeID=5&filterBy_jobTypes=EXPERIENCED&filterBy_status=OPEN&orderBy_direction=DESC&orderBy_field=RECENT&page={page}",
    "intern": "/list/intern?page={page}",
    "contest": "/list/contest?page={page}",
    "activity": "/list/activity?page={page}",
    "education": "/list/education?page={page}",
}

EDUCATION_LABEL = {
    "NO_LIMIT": "학력무관",
    "HIGH_SCHOOL_GRADUATE": "고졸 이상",
    "COLLEGE_GRADUATE_2_3_YEARS": "초대졸 이상",
    "COLLEGE_GRADUATE_4_YEARS": "대졸(4년) 이상",
    "MASTER_DEGREE": "석사 이상",
    "DOCTOR_DEGREE": "박사 이상",
}
JOBTYPE_LABEL = {"NEW": "신입", "INTERN": "인턴", "EXPERIENCED": "경력", "CONTRACT": "계약직"}

_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def apollo_from_html(html: str) -> dict:
    m = _NEXT.search(html)
    if not m:
        raise ValueError("__NEXT_DATA__ 를 찾지 못함 (페이지 구조가 바뀌었을 수 있음)")
    data = json.loads(m.group(1))
    return data["props"]["pageProps"].get("__APOLLO_STATE__") or {}


def _deref(ap: dict, x):
    if isinstance(x, dict) and "__ref" in x:
        return ap.get(x["__ref"], {})
    return x or {}


def _names(ap: dict, refs) -> list:
    return [clean(_deref(ap, r).get("name")) for r in (refs or []) if _deref(ap, r).get("name")]


def _category_names(ap: dict, refs) -> list:
    """'전체' 같은 하위 분류는 상위 분류 이름으로 바꿔서 돌려줍니다."""
    out = []
    for r in refs or []:
        c = _deref(ap, r)
        name = clean(c.get("name"))
        parent = clean(_deref(ap, c.get("parent")).get("name")) if c.get("parent") else ""
        for n in (parent, name):
            if n and n != "전체" and n not in out:
                out.append(n)
    return out


def parse_list(ap: dict) -> tuple:
    """목록 페이지 → ([활동 dict...], 전체 건수)"""
    root = ap.get("ROOT_QUERY", {})
    key = next((k for k in root if k.startswith("activities")), None)
    if not key:
        return [], 0
    conn = root[key] or {}
    items = []
    for node in conn.get("nodes") or []:
        a = _deref(ap, node)
        if a.get("id"):
            items.append(dict(a, _categories=_category_names(ap, a.get("categories"))))
    return items, int(conn.get("totalCount") or 0)


def sector_of(a: dict):
    t = int(a.get("activityTypeID") or a.get("type") or 0)
    if t in (1, 2):
        return "activity"
    if t == 3:
        return "contest"
    if t == 6:
        return "education"
    if t == 5:
        jt = a.get("jobTypes") or []
        if "INTERN" in jt:
            return "intern"
        if "NEW" in jt:
            return "recruit"
        if "EXPERIENCED" in jt:
            return "career"
    return None  # 계약직 전용 공고 등은 제외


def _deadline(a: dict):
    rt = a.get("recruitType")
    if rt == "ASAP":
        return "asap", None
    if rt == "ALWAYS":
        return "always", None
    return "date", ms_to_date(a.get("recruitCloseAt"))


def build_posting(a: dict, ap: dict, detail: dict | None = None) -> Posting | None:
    """목록 항목(a)과 상세(detail, 없으면 목록 정보만)로 Posting 을 만듭니다."""
    d = dict(a)
    if detail:
        d.update({k: v for k, v in detail.items() if v is not None})
    sector = sector_of(d)
    if not sector:
        return None
    pid = str(d["id"])
    dtype, end = _deadline(d)

    cats = list(a.get("_categories") or [])
    for n in _category_names(ap, d.get("rootCategories")) + _category_names(ap, d.get("categories")):
        if n not in cats:
            cats.append(n)
    interests = _names(ap, d.get("interests"))
    target_labels = _names(ap, d.get("targets"))
    body = html_to_text(_deref(ap, d.get("detailText")).get("text", "")) if detail else ""

    target_text = extract_target(body)
    headcount = normalize_headcount(d.get("recruitScale")) or extract_headcount(body)

    employment = ""
    if sector in ("recruit", "intern", "career"):
        info = [_deref(ap, r) for r in d.get("recruitInformations") or []]
        intern_types = []
        for ri in info:
            intern_types += [n for n in _names(ap, ri.get("internTypes")) if n not in intern_types]
        employment = ", ".join(intern_types) if intern_types else ", ".join(JOBTYPE_LABEL.get(j, j) for j in d.get("jobTypes") or [])
        if not target_text:
            bits = {"recruit": ["신입"], "career": ["경력"]}.get(sector, [])
            if sector == "recruit" and "EXPERIENCED" in (d.get("jobTypes") or []):
                bits = ["신입·경력"]
            if d.get("education"):
                bits.append(EDUCATION_LABEL.get(d["education"], d["education"]))
            if d.get("isExpectedGraduateAllowed"):
                bits.append("졸업예정자 지원 가능")
            target_text = " · ".join(bits)
    if not target_text and target_labels:
        target_text = ", ".join(target_labels)

    targets = classify_targets(target_text, labels=target_labels)
    if is_youth_only(targets):
        return None  # 청소년·어린이 대상은 제외
    targets = drop_youth(targets)
    jt = d.get("jobTypes") or []
    if sector == "recruit" and "grad" not in targets:
        targets.insert(0, "grad")
    if (sector == "career" or "EXPERIENCED" in jt) and "career" not in targets:
        targets.insert(0 if sector == "career" else len(targets), "career")
    if sector == "intern" and not targets:
        targets = ["univ", "grad"]

    reward = ""
    if d.get("tenThousandUnitOfReward"):
        reward = f"총 상금 {int(d['tenThousandUnitOfReward']):,}만원"
    elif d.get("benefits"):
        reward = ", ".join(_names(ap, d.get("benefits")))
    if sector == "education" and d.get("cost") == 0:
        reward = (reward + ", " if reward else "") + "무료"

    apply_url = ""
    for u in (d.get("applyDetail"), d.get("homepageURL")):
        if isinstance(u, str) and u.startswith("http"):
            apply_url = u
            break

    regions = [clean(r.get("name")) for r in d.get("regions") or [] if isinstance(r, dict) and r.get("name")]
    title = clean(d.get("title"))
    return Posting(
        id=f"linkareer:{pid}",
        source="linkareer",
        sector=sector,
        title=title,
        org=clean(d.get("organizationName")),
        url=f"{BASE}/activity/{pid}",
        apply_url=apply_url,
        start=ms_to_date(d.get("recruitStartAt")),
        end=end,
        deadline_type=dtype,
        target_text=target_text,
        targets=targets,
        headcount=headcount,
        fields=classify_fields(title, categories=cats + interests),
        tags=(cats + [i for i in interests if i not in cats])[:6],
        org_type=clean(d.get("organizationType")),
        employment=employment,
        region=", ".join(regions[:3]),
        reward=reward,
        partial=detail is None,
    )


class LinkareerSource(Source):
    name = "linkareer"

    def collect(self, session, prev: dict) -> list:
        today = today_kst()
        out, seen = [], set()
        details_left = settings.LINKAREER_MAX_DETAILS
        errors = 0
        for kind, pages in settings.LINKAREER_PAGES.items():
            for page in range(1, pages + 1):
                url = BASE + LIST_PATHS[kind].format(page=page)
                try:
                    ap = apollo_from_html(session.get(url).text)
                    items, total = parse_list(ap)
                except Exception as e:  # 한 쪽이 실패해도 나머지는 계속
                    log.warning("링커리어 목록 실패 %s: %s", url, e)
                    errors += 1
                    if errors >= 5:
                        raise
                    break
                for a in items:
                    pid = f"linkareer:{a['id']}"
                    if pid in seen or not sector_of(a):
                        continue
                    seen.add(pid)
                    p = self.reuse(prev, pid)
                    if p is None:
                        detail, dap = None, ap
                        if details_left > 0:
                            details_left -= 1
                            try:
                                dap = apollo_from_html(session.get(f"{BASE}/activity/{a['id']}").text)
                                detail = dap.get(f"Activity:{a['id']}") or None
                                dap = {**ap, **dap}
                            except Exception as e:
                                log.warning("링커리어 상세 실패 %s: %s", a["id"], e)
                        p = build_posting(a, dap, detail)
                        if p is None:
                            continue
                    else:
                        # 제목·마감은 목록 기준으로 최신화
                        dtype, end = _deadline(a)
                        p.title, p.deadline_type, p.end = clean(a.get("title")) or p.title, dtype, end
                    p.last_seen = today
                    out.append(p)
                if page * 20 >= total:
                    break
        log.info("링커리어: %d건 (상세 %d건 새로 열람)", len(out), settings.LINKAREER_MAX_DETAILS - details_left)
        return out
