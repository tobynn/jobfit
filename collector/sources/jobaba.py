"""잡아바 — 경기도일자리재단 채용 정보. 경기데이터드림 공식 Open API.

두 데이터를 한 키로 받음:
  - GGJOBABARECRUSTM  「경기도일자리재단 잡아바 채용정보」 (경기 민간 기업 공고)
  - JobFndtnPublJob   「경기도 내 공공일자리 정보」
필요한 것: 경기데이터드림(data.gg.go.kr) 인증키 → GitHub 저장소 Secret GG_API_KEY.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
from datetime import datetime, timedelta

from .. import settings
from ..classify import classify_fields
from ..model import Posting
from ..textutil import clean, today_kst, ymd
from .base import Source, SourceSkipped

log = logging.getLogger(__name__)

BASE = "https://openapi.gg.go.kr/"
PRIVATE = "GGJOBABARECRUSTM"
PUBLIC = "JobFndtnPublJob"

# 취준생·이직 준비 직장인과 거리가 먼 직무군은 받지 않음 (직업 대분류 이름 기준)
SKIP_FIELD = re.compile(r"운전|운송|생산직|채굴|농림|어업|청소|경비|음식|숙박|미용|돌봄")
KEEP_ANYWAY = re.compile(r"영업|마케팅|기획|사무|연구|개발|설계|품질|디자인|회계|인사|총무|IT")
NOT_A_POSTING = re.compile(r"합격자|면접\s*(시험\s*)?(계획|일정|장소)|결과\s*(발표|공고|안내)|취소\s*공고|정정\s*공고")


def parse_json(data: dict, service: str) -> tuple:
    if "RESULT" in data:  # 오류일 때는 서비스 이름 없이 RESULT 만 옴
        res = data["RESULT"]
        if res.get("CODE") == "INFO-200":
            return [], 0
        raise RuntimeError(f"잡아바 오류 응답: {res.get('CODE')} {res.get('MESSAGE', '')}".strip())
    block = data.get(service)
    if not isinstance(block, list) or not block:
        raise RuntimeError(f"잡아바 응답에 {service} 항목이 없음")
    head = block[0].get("head", [])
    res = next((h["RESULT"] for h in head if "RESULT" in h), {})
    if res and res.get("CODE") != "INFO-000":
        raise RuntimeError(f"잡아바 오류 응답: {res.get('CODE')} {res.get('MESSAGE', '')}".strip())
    total = next((h["list_total_count"] for h in head if "list_total_count" in h), 0)
    rows = block[1].get("row", []) if len(block) > 1 else []
    return rows, int(total or 0)


def _pid(*parts) -> str:
    return hashlib.sha1("|".join(clean(p) for p in parts).encode()).hexdigest()[:12]


def _deadline(end, today):
    """2050-12-31 같은 먼 날짜는 상시모집으로 봄."""
    if end and end > (datetime.strptime(today, "%Y-%m-%d") + timedelta(days=400)).strftime("%Y-%m-%d"):
        return None, "always"
    return end, "date"


def build_private(r: dict, today: str):
    title = clean(r.get("PBANC_CONT"))
    field = clean(r.get("RECRUT_FIELD_NM"))
    if not title or NOT_A_POSTING.search(title):
        return None
    if field and SKIP_FIELD.search(field) and not KEEP_ANYWAY.search(title):
        return None
    career = clean(r.get("CAREER_DIV"))
    if "인턴" in title:
        sector = "intern"
    elif career == "경력":
        sector = "career"
    else:
        sector = "recruit"
    targets = {"신입": ["grad"], "경력": ["career"]}.get(career, ["grad", "career"])
    end, dtype = _deadline(ymd(r.get("RCPT_END_DE")), today)
    hire = clean(str(r.get("PBANC_FORM_DIV") or "").split("/")[0])
    headcount = r.get("EMPLMNT_PSNCNT")
    org = clean(r.get("ENTRPRS_NM"))
    return Posting(
        id=f"jobaba:{_pid(org, title, r.get('RCPT_BGNG_DE'))}",
        source="jobaba",
        sector=sector,
        title=title,
        org=org,
        url=clean(r.get("URL")) or "https://job.gg.go.kr",
        start=ymd(r.get("RCPT_BGNG_DE")),
        end=end,
        deadline_type=dtype,
        target_text=" · ".join(x for x in (career, clean(r.get("ACDMCR_DIV"))) if x),
        targets=targets,
        headcount=f"{headcount}명" if isinstance(headcount, int) and headcount > 0 else "",
        fields=classify_fields(title, categories=[field] if field else []),
        tags=[field] if field else [],
        org_type="경기 기업",
        employment=hire,
        region=("경기 " + clean(r.get("WORK_REGION_CONT"))).strip(),
        reward=clean(r.get("SALARY_COND")),
    )


def build_public(r: dict, today: str):
    title = clean(r.get("PBLANC_TITLE"))
    if not title or NOT_A_POSTING.search(title):
        return None
    org = clean(r.get("INST_NM"))
    end, dtype = _deadline(ymd(r.get("RECRUT_END_DE")), today)
    sector = "intern" if "인턴" in title else "career" if "경력" in title else "recruit"
    return Posting(
        id=f"jobaba:g{_pid(org, title, r.get('RECRUT_BEGIN_DE'))}",
        source="jobaba",
        sector=sector,
        title=title,
        org=org,
        url=clean(r.get("DETAIL_PAGE_URL")) or "https://job.gg.go.kr",
        start=ymd(r.get("RECRUT_BEGIN_DE")),
        end=end,
        deadline_type=dtype,
        targets=["career"] if sector == "career" else ["grad", "career"],
        fields=classify_fields(title, categories=["공공기관"]),
        tags=["경기 공공일자리"],
        org_type="공공기관",
    )


def _open(p, today) -> bool:
    return p.deadline_type != "date" or (bool(p.end) and p.end >= today)


class JobabaSource(Source):
    name = "jobaba"

    def collect(self, session, prev: dict) -> list:
        key = os.environ.get("GG_API_KEY", "").strip()
        if not key:
            raise SourceSkipped("GG_API_KEY 가 없어 건너뜀")
        today = today_kst()
        out = {}
        for p in self._public(session, key, today) + self._private(session, key, today):
            if p.id in out:
                continue
            old = prev.get(p.id)
            p.first_seen = old.first_seen if old else ""
            p.last_seen = today
            out[p.id] = p
        log.info("잡아바: 접수 중 %d건", len(out))
        return list(out.values())

    def _page(self, session, key, service, page, size):
        r = session.get(BASE + service, params={"KEY": key, "Type": "json", "pIndex": page, "pSize": size},
                        check_robots=False, timeout=(20, 60), retries=1, backoff=5)
        return parse_json(r.json(), service)

    def _public(self, session, key, today) -> list:
        size = settings.JOBABA_PAGE_SIZE
        rows, total = self._page(session, key, PUBLIC, 1, size)
        for page in range(2, min(-(-total // size), settings.JOBABA_PUBLIC_MAX_PAGES) + 1):
            rows += self._page(session, key, PUBLIC, page, size)[0]
        items = [p for p in (build_public(r, today) for r in rows) if p and _open(p, today)]
        log.info("잡아바 공공일자리: 전체 %d건 중 %d건", total, len(items))
        return items

    def _private(self, session, key, today) -> list:
        """민간 공고는 50만 건 넘게 쌓여 있고 최신 공고가 끝쪽에 있음 → 끝에서부터 거꾸로 읽다가
        접수 중인 공고가 거의 없는 쪽이 나오면 멈춤."""
        size = settings.JOBABA_PAGE_SIZE
        _, total = self._page(session, key, PRIVATE, 1, 1)
        last = -(-total // size)
        items, page, read = [], last, 0
        while page >= 1 and read < settings.JOBABA_PRIVATE_MAX_PAGES:
            rows = self._page(session, key, PRIVATE, page, size)[0]
            read += 1
            open_rows = [r for r in rows if (ymd(r.get("RCPT_END_DE")) or "9999") >= today]
            items += [p for p in (build_private(r, today) for r in open_rows) if p]
            if rows and len(open_rows) < len(rows) * 0.05 and read >= 2:
                break
            page -= 1
        log.info("잡아바 민간: 전체 %d건, 끝에서 %d쪽 읽어 %d건", total, read, len(items))
        return items
