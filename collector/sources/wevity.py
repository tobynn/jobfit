"""위비티 (wevity.com) — 공모전·대외활동 전문 사이트. robots.txt 가 전체 수집을 허용합니다."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

from bs4 import BeautifulSoup

from .. import settings
from ..classify import classify_fields, classify_targets, drop_youth, is_youth_only
from ..model import Posting
from ..textutil import clean, extract_headcount, extract_target, html_to_text, today_kst, ymd
from .base import Source

log = logging.getLogger(__name__)

BASE = "https://www.wevity.com/"
CONTEST_WORDS = re.compile(r"공모전|공모|경진대회|대회|콘테스트|챌린지|해커톤|어워드|아이디어톤|백일장|사진전")
EDU_WORDS = re.compile(r"교육생|부트캠프|아카데미|특강|강의|교육과정|과정 모집|클래스|워크숍|캠프 참가자")


def _dday(text: str):
    m = re.search(r"D-(\d+)", text)
    if m:
        return int(m.group(1))
    return 0 if re.search(r"D-?day", text, re.I) else None


def list_url(cidx, mode: str, page: int) -> str:
    cat = f"&gub=1&cidx={cidx}" if cidx else ""
    return f"{BASE}?c=find&s=1{cat}&gbn=list&mode={mode}&gp={page}"


def detail_url(ix: str) -> str:
    return f"{BASE}?c=find&s=1&gbn=view&ix={ix}"


def parse_list(html: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for li in soup.select("div.ms-list ul.list > li"):
        if "top" in (li.get("class") or []):
            continue
        a = li.select_one("div.tit > a")
        if not a:
            continue
        m = re.search(r"ix=(\d+)", a.get("href", ""))
        if not m:
            continue
        for s in a.select("span"):
            s.decompose()
        sub = li.select_one("div.sub-tit")
        fields_txt = clean(sub.get_text()) if sub else ""
        fields_txt = re.sub(r"^분야\s*:\s*", "", fields_txt)
        day = li.select_one("div.day")
        status = day.select_one("span.dday") if day else None
        out.append({
            "ix": m.group(1),
            "title": clean(a.get_text()),
            "tags": [t.strip() for t in fields_txt.split(",") if t.strip()],
            "org": clean(li.select_one("div.organ").get_text()) if li.select_one("div.organ") else "",
            "status": clean(status.get_text()) if status else "",
            "dday": _dday(clean(day.get_text()) if day else ""),
        })
    return out


def parse_detail(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    info = {}
    for li in soup.select("ul.cd-info-list > li"):
        label = li.select_one("span.tit")
        if not label:
            continue
        key = clean(label.get_text())
        link = li.select_one("a[href^=http]")
        label.decompose()
        for s in li.select("span.cil-dday"):
            s.decompose()
        info[key] = {"text": clean(li.get_text()), "href": link.get("href") if link else ""}
    body = soup.select_one("#viewContents")
    title = soup.select_one("div.tit-area h6.tit")
    return {
        "info": info,
        "body": html_to_text(str(body)) if body else "",
        "title": clean(title.get_text()) if title else "",
    }


def decide_sector(title: str, tags: list, list_kind: str) -> str:
    if CONTEST_WORDS.search(title):
        return "contest"
    if EDU_WORDS.search(title):
        return "education"
    if list_kind in ("activity", "volunteer", "career") or any(t in ("대외활동/서포터즈", "봉사활동") for t in tags):
        return "activity"
    return "contest"


def build_posting(item: dict, detail: dict | None, list_kind: str):
    info = (detail or {}).get("info", {})
    body = (detail or {}).get("body", "")
    period = info.get("접수기간", {}).get("text", "")
    start = end = None
    if "~" in period:
        a, b = period.split("~", 1)
        start, end = ymd(a), ymd(b)
    elif period:
        end = ymd(period)
    if end is None and item.get("dday") is not None:
        end = (datetime.strptime(today_kst(), "%Y-%m-%d") + timedelta(days=item["dday"])).strftime("%Y-%m-%d")
    labels = [t.strip() for t in info.get("응모대상", {}).get("text", "").split(",") if t.strip()]
    target_text = extract_target(body) or ", ".join(labels)
    targets = classify_targets(target_text, labels=labels)
    if is_youth_only(targets):
        return None  # 청소년·어린이 대상은 제외
    tags = item["tags"] or [t.strip() for t in info.get("분야", {}).get("text", "").split(",") if t.strip()]
    title = item["title"] or (detail or {}).get("title", "")
    reward = info.get("총 상금", {}).get("text", "")
    if reward in ("", "-", "없음"):
        reward = ""
    org = info.get("주최/주관", {}).get("text") or item["org"]
    return Posting(
        id=f"wevity:{item['ix']}",
        source="wevity",
        sector=decide_sector(title, tags, list_kind),
        title=title,
        org=clean(org),
        url=detail_url(item["ix"]),
        apply_url=info.get("홈페이지", {}).get("href", ""),
        start=start,
        end=end,
        deadline_type="date",
        target_text=target_text,
        targets=drop_youth(targets),
        headcount=extract_headcount(body),
        fields=classify_fields(title, weak_tags=tags),
        tags=tags[:6],
        reward=f"총 상금 {reward}" if reward and re.search(r"\d", reward) and "상금" not in reward else reward,
        partial=detail is None,
    )


class WevitySource(Source):
    name = "wevity"

    def collect(self, session, prev: dict) -> list:
        today = today_kst()
        out, seen = [], set()
        details_left = settings.WEVITY_MAX_DETAILS
        failures = 0
        for kind, (cidx, pages) in settings.WEVITY_LISTS.items():
            for mode, n_pages in (("soon", 1), ("ing", pages)):
                for page in range(1, n_pages + 1):
                    try:
                        items = parse_list(session.get(list_url(cidx, mode, page)).text)
                    except Exception as e:
                        log.warning("위비티 목록 실패 %s %s p%d: %s", kind, mode, page, e)
                        failures += 1
                        if failures >= 4:
                            raise
                        break
                    if not items:
                        break
                    for it in items:
                        pid = f"wevity:{it['ix']}"
                        if pid in seen:
                            continue
                        seen.add(pid)
                        p = self.reuse(prev, pid)
                        if p is None:
                            detail = None
                            if details_left > 0:
                                details_left -= 1
                                try:
                                    detail = parse_detail(session.get(detail_url(it["ix"])).text)
                                except Exception as e:
                                    log.warning("위비티 상세 실패 %s: %s", it["ix"], e)
                            p = build_posting(it, detail, kind)
                            if p is None:
                                continue
                        p.last_seen = today
                        out.append(p)
        log.info("위비티: %d건 (상세 %d건 새로 열람)", len(out), settings.WEVITY_MAX_DETAILS - details_left)
        return out
