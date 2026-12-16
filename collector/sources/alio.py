"""잡알리오 — 공공기관(공기업·준정부기관) 채용 공고. 공공데이터포털 공식 Open API.

필요한 것: 공공데이터포털(data.go.kr)에서 「재정경제부_공공기관 채용정보 조회서비스」(15125273)
활용신청 후 받은 일반 인증키(Decoding) → GitHub 저장소 Secret `DATA_GO_KR_KEY`.
"""
from __future__ import annotations

import logging
import os
from urllib.parse import unquote

from .. import settings
from ..classify import classify_fields, classify_targets
from ..model import Posting
from ..textutil import clean, extract_target, html_to_text, normalize_headcount, today_kst, ymd
from .base import Source, SourceSkipped

log = logging.getLogger(__name__)

# 공공데이터포털이 해외(GitHub) 서버의 HTTPS 연결을 자주 늦게 받아서, 안 되면 HTTP 주소로 한 번 더 시도
ENDPOINTS = [
    "https://apis.data.go.kr/1051000/recruitment/list",
    "http://apis.data.go.kr/1051000/recruitment/list",
]
ENDPOINT = ENDPOINTS[0]
INTERN_CODES = {"R1060", "R1070"}           # 청년인턴(체험형/채용형)
NEWBIE_CODES = {"R2010", "R2030"}           # 신입, 신입+경력
CAREER_CODES = {"R2020", "R2030"}           # 경력, 신입+경력


def _codes(v) -> set:
    if isinstance(v, list):
        return {str(x).strip() for x in v}
    return {c.strip() for c in str(v or "").replace("|", ",").split(",") if c.strip()}


def _text(v) -> str:
    return clean(", ".join(map(str, v)) if isinstance(v, list) else v)


def parse_response(data: dict) -> tuple:
    if str(data.get("resultCode")) not in ("0", "00", "200", "0000"):
        raise RuntimeError(f"잡알리오 오류 응답: {data.get('resultCode')} {data.get('resultMsg')}")
    rows = data.get("result")
    if isinstance(rows, dict):
        rows = rows.get("item", [])
    rows = [r.get("item", r) if isinstance(r, dict) else r for r in (rows or [])]
    return [r for r in rows if isinstance(r, dict)], int(data.get("totalCount") or 0)


def build_posting(r: dict):
    hire = _codes(r.get("hireTypeLst"))
    career = _codes(r.get("recrutSe"))
    title = clean(r.get("recrutPbancTtl"))
    se_name = _text(r.get("recrutSeNm"))
    is_intern = bool(hire & INTERN_CODES) or "인턴" in title
    is_new = bool(career & NEWBIE_CODES) or "신입" in se_name
    is_career = bool(career & CAREER_CODES) or "경력" in se_name
    if not (is_intern or is_new or is_career):
        return None
    sector = "intern" if is_intern else "recruit" if is_new else "career"
    if r.get("ongoingYn") == "N":
        return None
    pid = clean(r.get("recrutPblntSn"))
    qual_lines = html_to_text(str(r.get("aplyQlfcCn") or ""))
    qual = clean(qual_lines)
    target_text = extract_target(qual_lines) or (qual[:139] + "…" if len(qual) > 140 else qual)
    edu = _text(r.get("acbgCondNmLst"))
    if edu and edu not in target_text:
        target_text = f"{edu} · {target_text}" if target_text else edu
    ncs = [n.strip() for n in _text(r.get("ncsCdNmLst")).split(",") if n.strip()]
    targets = [t for t in classify_targets(target_text) if t != "youth"]
    if (is_new or is_intern) and "grad" not in targets:
        targets.insert(0, "grad")
    if is_career and "career" not in targets:
        targets.insert(0 if sector == "career" else len(targets), "career")
    src = clean(r.get("srcUrl"))
    return Posting(
        id=f"alio:{pid}",
        source="alio",
        sector=sector,
        title=title,
        org=clean(r.get("instNm")),
        url=f"https://job.alio.go.kr/recruitview.do?idx={pid}" if pid.isdigit() else "https://job.alio.go.kr/recruit.do",
        apply_url=src if src.startswith("http") else "",
        start=ymd(r.get("pbancBgngYmd")),
        end=ymd(r.get("pbancEndYmd")),
        target_text=target_text,
        targets=targets,
        headcount=normalize_headcount(str(r.get("recrutNope") or "")),
        fields=classify_fields(title, categories=ncs),
        tags=ncs[:6],
        org_type="공공기관",
        employment=" · ".join(x for x in (se_name, _text(r.get("hireTypeNmLst"))) if x),
        region=_text(r.get("workRgnNmLst"))[:40],
    )


class AlioSource(Source):
    name = "alio"

    def collect(self, session, prev: dict) -> list:
        key = os.environ.get("DATA_GO_KR_KEY", "").strip()
        if not key:
            raise SourceSkipped("DATA_GO_KR_KEY 가 없어 건너뜀")
        if "%" in key:
            key = unquote(key)
        today = today_kst()
        out = []
        endpoint = None
        for page in range(1, settings.ALIO_MAX_PAGES + 1):
            params = {"serviceKey": key, "pageNo": page, "numOfRows": 100, "resultType": "json", "ongoingYn": "Y"}
            r, endpoint = self._fetch(session, params, endpoint)
            rows, total = parse_response(r.json())
            for row in rows:
                p = build_posting(row)
                if p:
                    old = prev.get(p.id)
                    p.first_seen = old.first_seen if old else ""
                    p.last_seen = today
                    out.append(p)
            if page * 100 >= total or not rows:
                break
        log.info("잡알리오: %d건 (%s)", len(out), endpoint)
        return out

    @staticmethod
    def _fetch(session, params, preferred=None):
        """연결 대기 30초, 주소마다 4번까지 (10·20·30초 쉬고) 시도. 한 번 된 주소는 다음 쪽에서도 먼저 씀."""
        order = [preferred] + [e for e in ENDPOINTS if e != preferred] if preferred else ENDPOINTS
        last = None
        for ep in order:
            try:
                r = session.get(ep, params=params, check_robots=False, headers={"Accept": "application/json"},
                                timeout=(30, 60), retries=3, backoff=10)
                return r, ep
            except Exception as e:
                last = e
                log.warning("잡알리오 %s 연결 실패, 다음 주소 시도: %s", ep.split("/")[0] + "//" + ep.split("/")[2], e)
        raise last
