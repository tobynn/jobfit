"""사람인 — 민간 기업 신입·인턴 공고. 사람인 공식 오픈API (oapi.saramin.co.kr).

필요한 것: https://oapi.saramin.co.kr 에서 이용 신청 → 승인 후 받은 access-key
→ GitHub 저장소 Secret `SARAMIN_ACCESS_KEY`. (승인까지 1~3일 걸릴 수 있음)
"""
from __future__ import annotations

import logging
import os
from datetime import datetime

from .. import settings
from ..classify import classify_fields, classify_targets
from ..model import Posting
from ..textutil import KST, clean, today_kst
from .base import Source, SourceSkipped

log = logging.getLogger(__name__)

ENDPOINT = "https://oapi.saramin.co.kr/job-search"
# (섹터, 요청 조건) — job_type 4: 인턴직 / exp_cd 1: 신입, 2: 경력, 3: 신입·경력
QUERIES = [
    ("intern", {"job_type": "4"}),
    ("recruit", {"exp_cd": "1", "keywords": "공채"}),
    ("recruit", {"exp_cd": "1", "keywords": "신입사원"}),
    ("recruit", {"exp_cd": "3"}),
    ("career", {"exp_cd": "2"}),
]


def _ts(v):
    try:
        return datetime.fromtimestamp(int(v), tz=KST).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return None


def _name(d, key):
    v = (d or {}).get(key) or {}
    return clean(v.get("name") if isinstance(v, dict) else v)


def build_posting(job: dict, sector: str):
    pos = job.get("position") or {}
    title = clean(pos.get("title"))
    jobtype = _name(pos, "job-type")
    if sector == "recruit" and "인턴" in jobtype:
        sector = "intern"
    exp = _name(pos, "experience-level")
    edu = _name(pos, "required-education-level")
    target_text = " · ".join(x for x in (exp, edu) if x)
    cats = [c for c in (_name(pos, "job-mid-code"), _name(pos, "job-code"), _name(pos, "industry")) if c]
    close_type = _name(job, "close-type")
    dtype = "date"
    end = _ts(job.get("expiration-timestamp"))
    if "채용시" in close_type:
        dtype, end = "asap", None
    elif "상시" in close_type:
        dtype, end = "always", None
    targets = [x for x in classify_targets(target_text) if x != "youth"]
    if sector != "career" and "grad" not in targets:
        targets.insert(0, "grad")
    if (sector == "career" or "경력" in exp) and "career" not in targets:
        targets.append("career")
    return Posting(
        id=f"saramin:{job.get('id')}",
        source="saramin",
        sector=sector,
        title=title,
        org=clean(((job.get("company") or {}).get("detail") or {}).get("name")),
        url=clean(job.get("url")),
        start=_ts(job.get("opening-timestamp")),
        end=end,
        deadline_type=dtype,
        target_text=target_text,
        targets=targets,
        fields=classify_fields(title, categories=cats + [clean(job.get("keyword"))]),
        tags=[c for part in cats for c in part.split(",")][:6],
        employment=jobtype,
        region=_name(pos, "location").replace("&gt;", ">")[:40],
    )


class SaraminSource(Source):
    name = "saramin"

    def collect(self, session, prev: dict) -> list:
        key = os.environ.get("SARAMIN_ACCESS_KEY", "").strip()
        if not key:
            raise SourceSkipped("SARAMIN_ACCESS_KEY 가 없어 건너뜀")
        today = today_kst()
        out, seen = [], set()
        for sector, cond in QUERIES:
            for page in range(settings.SARAMIN_MAX_PAGES):
                params = {"access-key": key, "start": page, "count": 110, "sort": "pd", **cond}
                r = session.get(ENDPOINT, params=params, check_robots=False, headers={"Accept": "application/json"})
                jobs = ((r.json().get("jobs") or {}).get("job")) or []
                for j in jobs:
                    p = build_posting(j, sector)
                    if p.id in seen or not p.title:
                        continue
                    seen.add(p.id)
                    old = prev.get(p.id)
                    p.first_seen = old.first_seen if old else ""
                    p.last_seen = today
                    out.append(p)
                if len(jobs) < 110:
                    break
        log.info("사람인: %d건", len(out))
        return out
