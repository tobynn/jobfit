"""나라일터 — 국가·지방공무원, 공공기관, 교육청 채용 공고. 공공데이터포털 공식 Open API.

필요한 것: 공공데이터포털(data.go.kr)에서 「인사혁신처_공공취업정보 조회 서비스」(15156780)
활용신청 (자동 승인). 잡알리오와 같은 계정이면 같은 키 DATA_GO_KR_KEY 를 그대로 씀.
다른 계정에서 신청했다면 그 계정의 일반 인증키(Decoding)를 Secret NARAIL_KEY 로 넣으면 그걸 먼저 씀.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta
from urllib.parse import unquote

from .. import settings
from ..classify import classify_fields
from ..model import Posting
from ..textutil import clean, today_kst, ymd
from .base import Source, SourceSkipped

log = logging.getLogger(__name__)

ENDPOINTS = [
    "https://apis.data.go.kr/1760000/PblJobService/getList",
    "http://apis.data.go.kr/1760000/PblJobService/getList",
]

# 공고 유형 (명세서와 실제 응답에서 type01/type02 자리가 뒤바뀌어 와서 앞 글자로 구분)
KIND = {"e01": "공개경쟁채용", "e02": "경력경쟁채용", "e03": "계약직", "e04": "행정지원인력",
        "e06": "공모직위", "e07": "전입공모", "e10": "교육공무직"}
ORG = {"g01": "국가공무원", "g02": "지방공무원", "g03": "공공기관", "g04": "교육청"}

# 채용공고가 아닌 안내 글, 현직 공무원만 지원하는 전입·전보 모집은 뺌
NOT_A_POSTING = re.compile(r"합격자|면접\s*(시험\s*)?(계획|일정|장소)|시험\s*장소|결과\s*(발표|공고|안내)|응시자\s*유의"
                           r"|전입|전보|비상임|정정\s*공고|취소\s*공고|연기\s*공고|추가\s*합격")


def parse_xml(text: str) -> tuple:
    code = re.search(r"<resultCode>([^<]*)</resultCode>", text)
    if not code:
        msg = re.search(r"<returnAuthMsg>([^<]*)</returnAuthMsg>|<errMsg>([^<]*)</errMsg>", text)
        raise RuntimeError("나라일터 오류 응답: " + (next((g for g in msg.groups() if g), "") if msg else text[:120]))
    if code.group(1).strip() not in ("00", "0"):
        msg = re.search(r"<resultMsg>([^<]*)</resultMsg>", text)
        raise RuntimeError(f"나라일터 오류 응답: {code.group(1).strip()} {msg.group(1) if msg else ''}".strip())
    items = []
    for block in re.findall(r"<item>(.*?)</item>", text, re.S):
        row = {k: _unescape(v.strip()) for k, v in re.findall(r"<(\w+)>(.*?)</\1>", block, re.S)}
        items.append(row)
    total = re.search(r"<totalCount>(\d+)</totalCount>", text)
    return items, int(total.group(1)) if total else 0


def _unescape(s: str) -> str:
    s = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", s, flags=re.S)
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'").replace("&amp;", "&")


def build_posting(r: dict):
    title = clean(r.get("title"))
    if not title or NOT_A_POSTING.search(title):
        return None
    codes = {clean(r.get("type01")), clean(r.get("type02"))}
    kind = next((KIND[c] for c in codes if c in KIND), "")
    org_kind = next((ORG[c] for c in codes if c in ORG), "")
    if kind == "전입공모":
        return None
    if "인턴" in title:
        sector, targets = "intern", ["grad"]
    elif kind in ("경력경쟁채용", "공모직위") or "경력" in title:
        sector, targets = "career", ["career"]
    else:
        sector, targets = "recruit", ["grad", "career"]
    idx = clean(r.get("idx"))
    return Posting(
        id=f"narail:{idx}",
        source="narail",
        sector=sector,
        title=title,
        org=clean(r.get("insttname")),
        url=f"https://www.gojobs.go.kr/apmView.do?empmnsn={idx}&searchJobsecode=020&menuNo=401&selMenuNo=400",
        start=ymd(r.get("begindate")) or ymd(r.get("regdate")),
        end=ymd(r.get("enddate")),
        targets=targets,
        fields=classify_fields(title, categories=["공공기관"] if org_kind else []),
        tags=[t for t in (org_kind, kind) if t],
        org_type="공공기관" if org_kind in ("공공기관", "") else org_kind,
        employment=kind,
    )


class NarailSource(Source):
    name = "narail"

    def collect(self, session, prev: dict) -> list:
        key = (os.environ.get("NARAIL_KEY") or os.environ.get("DATA_GO_KR_KEY") or "").strip()
        if not key:
            raise SourceSkipped("DATA_GO_KR_KEY 가 없어 건너뜀")
        if "%" in key:
            key = unquote(key)
        today = today_kst()
        base = datetime.strptime(today, "%Y-%m-%d")
        # 2026-12-27 확인: YYYY-MM-DD 로 보내면 날짜 범위가 무시되고 전체(5천여 건)가 와서, 응답과 같은 YYYYMMDD 로 보냄.
        # 그래도 무시될 수 있으니 아래에서 모든 쪽을 읽음
        since = (base - timedelta(days=settings.NARAIL_REG_DAYS)).strftime("%Y%m%d")
        until = (base + timedelta(days=180)).strftime("%Y%m%d")
        out, seen, endpoint = [], set(), None
        page, total = 1, 0
        # 정렬이 날짜순이 아니라서 등록일 범위 안의 모든 쪽을 읽음
        while page <= settings.NARAIL_MAX_PAGES:
            params = {"serviceKey": key, "pageNo": page, "numOfRows": 100, "Sort_order": "desc",
                      "Begin_de": since, "End_de": until}
            r, endpoint = self._fetch(session, params, endpoint)
            rows, total = parse_xml(r.text)
            for row in rows:
                p = build_posting(row)
                if not p or p.id in seen or (p.end and p.end < today):
                    continue
                seen.add(p.id)
                old = prev.get(p.id)
                p.first_seen = old.first_seen if old else ""
                p.last_seen = today
                out.append(p)
            if page * 100 >= total or not rows:
                break
            page += 1
        log.info("나라일터: 전체 %d건 중 접수 중 %d건 (%d쪽)", total, len(out), page)
        return out

    @staticmethod
    def _fetch(session, params, preferred=None):
        order = [preferred] + [e for e in ENDPOINTS if e != preferred] if preferred else ENDPOINTS
        last = None
        for ep in order:
            try:
                # 잡알리오와 같은 서버라 막힌 날은 같이 막힘 → 오래 붙잡지 않고 2시간마다 재시도 워크플로에 맡김
                return session.get(ep, params=params, check_robots=False, timeout=(20, 60), retries=1, backoff=5), ep
            except Exception as e:
                last = e
                log.warning("나라일터 %s 연결 실패, 다음 주소 시도: %s", ep.split("/")[2], e)
        raise last
