"""지난 결과와 이번 수집을 합치고, 마감된 공고를 빼고, 출처 간 중복을 정리합니다."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from . import settings
from .model import Posting
from .textutil import norm_title

SOURCE_PRIORITY = {"linkareer": 0, "alio": 1, "saramin": 2, "superookie": 3, "wevity": 4}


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


def dedupe(items: list) -> list:
    """같은 공고가 여러 출처에 있으면 정보가 더 많은 쪽 하나만 남기고, 빈 칸은 서로 채웁니다."""
    groups: list = []
    by_end: dict = {}  # 마감일이 같은 것끼리만 비교 (빠르고 오탐이 적음)
    for p in sorted(items, key=_richness, reverse=True):
        key = norm_title(p.title)
        match = None
        for g in _neighbors(by_end, p.end):
            q = g[0]
            if any(x.source == p.source for x in g):
                continue
            nq = norm_title(q.title)
            short = min(len(nq), len(key))
            if nq == key or (short >= 8 and (nq in key or key in nq)) or (short >= 8 and SequenceMatcher(None, nq, key).ratio() >= 0.85):
                match = g
                break
        if match:
            match.append(p)
        else:
            g = [p]
            groups.append(g)
            by_end.setdefault(p.end or "", []).append(g)
    out = []
    for g in groups:
        best = g[0]
        for other in g[1:]:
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
