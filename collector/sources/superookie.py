"""슈퍼루키 (superookie.com) — 대외활동·공모전·교육 공고.

robots.txt 가 전체 수집을 허용하고, 검색엔진용 사이트맵(sitemap-activities.xml)에 공고 주소와
수정 시각이 올라옵니다. 최근 수정된 공고의 상세 페이지(서버에서 완성된 HTML)만 엽니다.
※ 슈퍼루키 '채용' 목록은 로그인 토큰이 필요한 API 로만 열려서 수집하지 않습니다.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

from bs4 import BeautifulSoup

from .. import settings
from ..classify import classify_fields, classify_targets, drop_youth, is_youth_only
from ..model import Posting
from ..textutil import clean, extract_headcount, extract_target, html_to_text, normalize_headcount, today_kst, ymd
from .base import Source

log = logging.getLogger(__name__)

BASE = "https://www.superookie.com"
SITEMAP = BASE + "/sitemap-activities.xml"
SECTION_LABELS = {"모집대상", "참가대상", "지원대상", "지원자격", "참가자격", "모집인원", "선발인원", "혜택", "활동혜택", "시상", "시상내역", "활동내용", "지원방법"}
BADGE_SECTOR = {"공모전": "contest", "교육": "education", "대외활동": "activity", "동아리": "activity", "봉사활동": "activity"}


def parse_sitemap(xml: str, since: str) -> list:
    """사이트맵 → [(id, lastmod)] — since(YYYY-MM-DD) 이후 수정된 것만, 최근 순."""
    out = []
    for m in re.finditer(r"<url>\s*<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", xml):
        loc, lastmod = m.group(1), m.group(2)
        am = re.search(r"/activities/([0-9a-f]{24})", loc)
        if am and lastmod[:10] >= since:
            out.append((am.group(1), lastmod))
    out.sort(key=lambda x: x[1], reverse=True)
    return out


def parse_detail(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    head = soup.select_one('[data-slot="activity-detail-header"]')
    badge = clean(head.select_one('[data-slot="badge"]').get_text()) if head and head.select_one('[data-slot="badge"]') else ""
    h1 = soup.select_one("h1")
    ps = [clean(p.get_text()) for p in head.find_all("p", recursive=False)] if head else []
    info = {}
    for row in soup.select('dl[aria-label="모집 정보"] > div'):
        dt, dd = row.find("dt"), row.find("dd")
        if dt and dd:
            info[clean(dt.get_text())] = clean(dd.get_text())
    sections = {}
    for h3 in soup.find_all("h3"):
        label = clean(h3.get_text()).replace(" ", "")
        if label in SECTION_LABELS and label not in sections:
            nxt = h3.find_next_sibling()
            if nxt is not None:
                sections[label] = clean(nxt.get_text(" "))
    apply_url = ""
    for a in soup.find_all("a", href=True):
        if "지원하기" in a.get_text() and a["href"].startswith("http"):
            apply_url = a["href"]
            break
    desc = soup.select_one('meta[property="og:title"]')
    og = clean(desc["content"]) if desc and desc.get("content") else ""
    if not badge and " | " in og:
        badge = og.split(" | ")[0]
    body = ""
    first = soup.find("h3", string=re.compile("|".join(SECTION_LABELS)))
    if first and first.parent:
        body = html_to_text(str(first.parent))
    return {
        "badge": badge,
        "title": clean(h1.get_text()) if h1 else "",
        "org": ps[0] if ps else "",
        "info": info,
        "sections": sections,
        "apply_url": apply_url,
        "body": body,
    }


def _deadline(info: dict):
    raw = info.get("지원 마감") or info.get("마감") or info.get("접수 마감") or ""
    if re.search(r"상시", raw):
        return "always", None
    if re.search(r"채용\s*시|선착순", raw):
        return "asap", None
    return "date", ymd(raw)


def build_posting(pid: str, d: dict):
    title = d["title"]
    if not title:
        return None
    sec = d["sections"]
    target_text = sec.get("모집대상") or sec.get("참가대상") or sec.get("지원대상") or sec.get("지원자격") or sec.get("참가자격") or extract_target(d["body"])
    if len(target_text) > 140:
        target_text = target_text[:139].rstrip() + "…"
    targets = classify_targets(target_text)
    if is_youth_only(targets):
        return None
    dtype, end = _deadline(d["info"])
    start_raw = d["info"].get("지원 시작") or d["info"].get("접수 시작") or ""
    reward = sec.get("혜택") or sec.get("활동혜택") or sec.get("시상") or sec.get("시상내역") or ""
    sector = BADGE_SECTOR.get(d["badge"], "activity")
    if sector == "activity" and re.search(r"공모전|경진대회|콘테스트|해커톤", title):
        sector = "contest"
    return Posting(
        id=f"superookie:{pid}",
        source="superookie",
        sector=sector,
        title=title,
        org=d["org"],
        url=f"{BASE}/activities/{pid}",
        apply_url=d["apply_url"],
        start=ymd(start_raw),
        end=end,
        deadline_type=dtype,
        target_text=target_text,
        targets=drop_youth(targets),
        headcount=normalize_headcount(sec.get("모집인원") or sec.get("선발인원") or "") or extract_headcount(d["body"]),
        fields=classify_fields(title, weak_tags=[sec.get("활동내용", "")]),
        tags=[d["badge"]] if d["badge"] else [],
        reward=reward[:80],
    )


class SuperookieSource(Source):
    name = "superookie"

    def collect(self, session, prev: dict) -> list:
        today = today_kst()
        since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=settings.SUPEROOKIE_RECENT_DAYS)).strftime("%Y-%m-%d")
        entries = parse_sitemap(session.get(SITEMAP).text, since)
        out = []
        left = settings.SUPEROOKIE_MAX_DETAILS
        for pid, _ in entries:
            key = f"superookie:{pid}"
            p = self.reuse(prev, key)
            if p is None:
                if left <= 0:
                    continue
                left -= 1
                try:
                    p = build_posting(pid, parse_detail(session.get(f"{BASE}/activities/{pid}").text))
                except Exception as e:
                    log.warning("슈퍼루키 상세 실패 %s: %s", pid, e)
                    continue
                if p is None:
                    continue
            p.last_seen = today
            out.append(p)
        log.info("슈퍼루키: %d건 (사이트맵 최근 %d건, 상세 %d건 새로 열람)", len(out), len(entries), settings.SUPEROOKIE_MAX_DETAILS - left)
        return out
