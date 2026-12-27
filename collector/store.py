"""지난 결과와 이번 수집을 합치고, 마감된 공고를 빼고, 출처 간 중복을 정리합니다."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from . import settings
from .model import Posting
from .textutil import clean

SOURCE_PRIORITY = {"linkareer": 0, "alio": 1, "narail": 2, "jasoseol": 3, "saramin": 4, "jobaba": 5, "superookie": 6, "wevity": 7}


def load(path: Path) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {d["id"]: Posting.from_dict(d) for d in data.get("postings", [])}


def merge(prev: dict, fresh_by_source: dict, failed_sources: set, today: str) -> list:
    """fresh_by_source: {출처: [Posting]} — 이번에 성공한 출처만.
    실패했거나 건너뛴 출처의 지난 공고는 (마감 전이면) 그대로 유지합니다."""
    merged: dict = {}
    for src, items in fresh_by_source.items():
        for p in items:
            old = prev.get(p.id)
            p.first_seen = (old.first_seen if old and old.first_seen else None) or p.first_seen or today
            merged[p.id] = p
    cutoff = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=settings.KEEP_UNSEEN_DAYS)).strftime("%Y-%m-%d")
    for pid, p in prev.items():
        if pid in merged:
            continue
        if p.source in failed_sources or p.source not in fresh_by_source:
            merged[pid] = p  # 이번에 확인 못 한 출처 → 일단 유지
        elif p.deadline_type == "date" and p.end:
            merged[pid] = p  # 목록 범위 밖으로 밀려났을 뿐 아직 마감 전일 수 있음
        elif (p.last_seen or "") >= cutoff:
            merged[pid] = p
    return [p for p in merged.values() if is_open(p, today)]


def is_open(p: Posting, today: str) -> bool:
    if p.deadline_type == "date":
        return bool(p.end) and p.end >= today
    return True


def _richness(p: Posting) -> int:
    return sum(bool(x) for x in (p.start, p.end, p.target_text, p.headcount, p.apply_url, p.reward)) * 10 - SOURCE_PRIORITY.get(p.source, 9)


def _neighbors(by_end: dict, end):
    if not end:
        return list(by_end.get("", []))
    d = datetime.strptime(end, "%Y-%m-%d")
    keys = [(d + timedelta(days=k)).strftime("%Y-%m-%d") for k in (0, -1, 1)]
    return [g for k in keys for g in by_end.get(k, [])]


_ORG_JUNK = re.compile(r"\(주\)|㈜|주식회사|\(재\)|재단법인|\(사\)|사단법인|유한회사|\(유\)")
_LEAD = re.compile(r"^\s*[\[【(]([^\]】)]{1,40})[\]】)]\s*")


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", _ORG_JUNK.sub("", clean(s).lower()))


def _org_ok(a: str, b: str) -> bool:
    if not a or not b:
        return True
    return a == b or (min(len(a), len(b)) >= 2 and (a in b or b in a))


def _keys(p: Posting) -> tuple:
    """(기관, 제목) 비교용 키.
    제목 앞 [대괄호]는 기관 이름일 때만 떼어 냄. [대구병원]처럼 같은 기관의 다른 지점·부서면
    남겨 둬야 '[대구병원] 공무직 채용'과 '[안산병원] 공무직 채용'이 하나로 합쳐지지 않음."""
    org = _norm(p.org)
    title = clean(p.title)
    m = _LEAD.match(title)
    while m:
        head = _norm(m.group(1))
        if not org:
            org = head
        if not head or head not in org:   # [창원OO병원]처럼 기관명보다 긴 건 지점 이름이라 남김
            break
        title = title[m.end():]
        m = _LEAD.match(title)
    title = re.sub(r"20\d{2}\s*(년|학년도|년도)?", "", title.lower())
    return org, re.sub(r"[^0-9a-z가-힣]", "", title)


def _gap(a, b):
    if not a or not b:
        return None
    return abs((datetime.strptime(a, "%Y-%m-%d") - datetime.strptime(b, "%Y-%m-%d")).days)


def _same(p: Posting, pk: tuple, q: Posting, qk: tuple) -> bool:
    (po, pt), (qo, qt) = pk, qk
    if not _org_ok(po, qo) or len(pt) < 4 or len(qt) < 4:
        return False
    gap = _gap(p.end, q.end)
    if p.source == q.source:
        # 같은 출처에 같은 기관이 똑같은 제목으로 두 번 올린 공고 (재등록·중복 게시)
        return pt == qt and po == qo and p.end == q.end and p.sector == q.sector
    if pt == qt:
        # 제목이 완전히 같고 기관도 같으면, 마감을 연장했거나 사이트마다 다르게 적은 경우까지 합침
        return gap is None or gap <= (45 if po and qo else 1)
    short = min(len(pt), len(qt))
    similar = short >= 8 and (pt in qt or qt in pt or SequenceMatcher(None, pt, qt).ratio() >= 0.85)
    return similar and gap is not None and gap <= 1


def dedupe(items: list) -> list:
    """같은 공고가 여러 번 있으면 정보가 더 많은 쪽 하나만 남기고, 빈 칸은 서로 채웁니다."""
    groups: list = []
    by_title: dict = {}   # 제목이 똑같은 것끼리
    by_end: dict = {}     # 마감일이 비슷한 것끼리 (제목이 조금 다른 경우)
    for p in sorted(items, key=_richness, reverse=True):
        pk = _keys(p)
        match = None
        seen = set()
        for g in by_title.get(pk[1], []) + _neighbors(by_end, p.end):
            if id(g) in seen:
                continue
            seen.add(id(g))
            if all(_same(p, pk, q, qk) for q, qk in g):
                match = g
                break
        if match:
            match.append((p, pk))
        else:
            g = [(p, pk)]
            groups.append(g)
            by_title.setdefault(pk[1], []).append(g)
            by_end.setdefault(p.end or "", []).append(g)
    out = []
    for g in groups:
        best = g[0][0]
        for other, _ in g[1:]:
            for f in ("start", "end", "target_text", "headcount", "apply_url", "reward", "org_type", "region"):
                if not getattr(best, f) and getattr(other, f):
                    setattr(best, f, getattr(other, f))
            for t in other.targets:
                if t not in best.targets:
                    best.targets.append(t)
        out.append(best)
    return out


def save(path: Path, postings: list, meta: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    postings = sorted(postings, key=lambda p: (p.end or "9999-99-99", p.title))
    payload = {"meta": meta, "postings": [p.to_dict() for p in postings]}
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
