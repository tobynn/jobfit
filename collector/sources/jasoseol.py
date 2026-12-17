"""자소설닷컴 (jasoseol.com) — 대기업·중견기업 신입·인턴·경력 채용 공고.

robots.txt 가 공고 페이지(/recruit/...) 수집을 허용하고, 검색엔진용 사이트맵
(sitemap/employment_companies.xml)에 공고 주소와 수정 시각이 최신순으로 올라옵니다.
최근 수정된 공고의 상세 페이지만 열고, 페이지에 같이 들어 있는 공고 데이터(__NEXT_DATA__)를 읽습니다.
한 번 열어 본 공고는 수정 시각이 바뀌지 않는 한 다시 열지 않습니다(마감된 것 포함).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta

from .. import settings
from ..classify import classify_fields, classify_targets
from ..model import Posting
from ..textutil import clean, extract_headcount, extract_target, html_to_text, today_kst, ymd
from .base import Source

log = logging.getLogger(__name__)

BASE = "https://jasoseol.com"
SITEMAP = BASE + "/sitemap/employment_companies.xml"
# 자소설닷컴 화면의 구분 이름 (사이트 스크립트에 있는 순서 그대로)
DIVISIONS = ["전체", "신입", "경력", "인턴", "계약직", "신입/경력", "신입/인턴", "교육"]
BUSINESS_SIZE = {"big_business": "대기업", "middle_market": "중견기업", "small_business": "중소기업",
                 "public": "공공기관/공기업", "foreign": "외국계기업", "startup": "스타트업"}
_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def parse_sitemap(xml: str, since: str) -> list:
    """사이트맵 → [(id, lastmod)] — since(YYYY-MM-DD) 이후 수정된 /recruit/ 공고만, 최근 순."""
    out = []
    for m in re.finditer(r"<loc>\s*https://jasoseol\.com/recruit/(\d+)\s*</loc>.*?<lastmod>([^<]+)</lastmod>", xml, re.S):
        pid, lastmod = m.group(1), m.group(2).strip()
        if lastmod[:10] >= since:
            out.append((pid, lastmod))
    out.sort(key=lambda x: (x[1], int(x[0])), reverse=True)
    return out


def parse_detail(html: str):
    m = _NEXT.search(html)
    if not m:
        return None
    e = (json.loads(m.group(1)).get("props", {}).get("pageProps", {}) or {}).get("initialEmploymentCompany")
    return e if isinstance(e, dict) and e.get("id") else None


def _sector(divs: set, title: str) -> str:
    if divs and divs <= {7}:
        return "education"
    if 3 in divs or (6 in divs and "인턴" in title):
        return "intern"
    if divs & {1, 5, 6}:
        return "recruit"
    if 2 in divs:
        return "career"
    if 4 in divs:  # 계약직만 있으면 제목으로 판단
        return "career" if "경력" in title and "신입" not in title else "recruit"
    if "인턴" in title:
        return "intern"
    return "career" if "경력" in title and "신입" not in title else "recruit"


def build_posting(e: dict, today: str):
    pid = str(e["id"])
    company = clean(e.get("name") or (e.get("company_group") or {}).get("name"))
    raw_title = clean(e.get("title"))
    if not raw_title or not company:
        return None
    end = ymd(e.get("end_time"))
    if end and end < today:
        return None
    jobs = [j for j in (e.get("employments") or []) if isinstance(j, dict)]
    divs = {int(j.get("division") or 0) for j in jobs}
    sector = _sector(divs, raw_title)
    labels = [DIVISIONS[d] for d in sorted(divs) if 0 < d < len(DIVISIONS)]
    fields_txt = [clean(j.get("field")) for j in jobs if clean(j.get("field"))]

    body = html_to_text(str(e.get("content") or ""))
    target_text = extract_target(body)
    if not target_text:
        target_text = "·".join(labels) + (" 지원 가능" if labels else "")
    targets = [t for t in classify_targets(target_text) if t not in ("youth", "anyone")]
    if divs & {1, 3, 5, 6} and "grad" not in targets:
        targets.insert(0, "grad")
    if divs & {2, 5} and "career" not in targets:
        targets.append("career")
    if sector == "intern" and "univ" not in targets and "졸업" not in target_text:
        targets.append("univ")
    if not targets:
        targets = ["grad"] if sector != "career" else ["career"]

    size = ((e.get("company_group") or {}).get("business_size")) or ""
    return Posting(
        id=f"jasoseol:{pid}",
        source="jasoseol",
        sector=sector,
        title=f"[{company}] {raw_title}" if company not in raw_title else raw_title,
        org=company,
        url=f"{BASE}/recruit/{pid}",
        apply_url=clean(e.get("employment_page_url")),
        start=ymd(e.get("start_time")),
        end=end,
        deadline_type="date" if end else "always",
        target_text=target_text[:140],
        targets=targets,
        headcount=extract_headcount(body),
        fields=classify_fields(raw_title, categories=fields_txt),
        tags=fields_txt[:6],
        org_type=BUSINESS_SIZE.get(size, ""),
        employment=" · ".join(labels),
    )


class JasoseolSource(Source):
    name = "jasoseol"

    def collect(self, session, prev: dict) -> list:
        today = today_kst()
        since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=settings.JASOSEOL_RECENT_DAYS)).strftime("%Y-%m-%d")
        entries = parse_sitemap(session.get(SITEMAP).text, since)
        # 지난번에 열어 본 공고의 수정 시각 {id: lastmod}. 마감·삭제된 것도 기억해서 다시 열지 않음
        seen = self.state.setdefault("lastmod", {})
        window = {pid for pid, _ in entries}
        for pid in list(seen):
            if pid not in window:
                del seen[pid]
        out, opened = [], 0
        for pid, lastmod in entries:
            key = f"jasoseol:{pid}"
            old = self.reuse(prev, key)
            if seen.get(pid) == lastmod or (old is not None and opened >= settings.JASOSEOL_MAX_DETAILS):
                if old is not None:
                    old.last_seen = today
                    out.append(old)
                continue
            if opened >= settings.JASOSEOL_MAX_DETAILS:
                continue
            opened += 1
            try:
                e = parse_detail(session.get(f"{BASE}/recruit/{pid}").text)
            except Exception as err:
                log.warning("자소설닷컴 상세 실패 %s: %s", pid, err)
                continue
            seen[pid] = lastmod
            p = build_posting(e, today) if e else None
            if p is None:
                continue
            p.last_seen = today
            out.append(p)
        log.info("자소설닷컴: %d건 (사이트맵 최근 %d건, 상세 %d건 새로 열람)", len(out), len(entries), opened)
        return out
