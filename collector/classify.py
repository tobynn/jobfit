"""공고 → 관심분야 · 대상 자동 분류 (키워드 점수 방식)."""
from __future__ import annotations

import re
from typing import Iterable

from .taxonomy import FIELDS, TARGET_ALIASES


def _compile(kw: str) -> re.Pattern:
    if kw.startswith("re:"):
        return re.compile(kw[3:])
    if re.fullmatch(r"[A-Za-z&]+", kw):
        # 영문 약어는 앞뒤가 영문이 아닐 때만 (예: 'AI'가 'MAIL'에 걸리지 않게)
        return re.compile(rf"(?<![A-Za-z]){re.escape(kw)}(?![A-Za-z])")
    return re.compile(re.escape(kw))


_FIELD_PATTERNS = {f["key"]: [_compile(k) for k in f["kw"]] for f in FIELDS}


def _hits(text: str) -> set:
    found = set()
    if not text:
        return found
    for key, pats in _FIELD_PATTERNS.items():
        if any(p.search(text) for p in pats):
            found.add(key)
    return found


def classify_fields(title: str, categories: Iterable[str] = (), weak_tags: Iterable[str] = (), max_fields: int = 3) -> list:
    """제목(가중치 3), 출처의 정식 분류(2), 느슨한 태그(1)로 점수를 매겨 상위 분야를 고릅니다."""
    score: dict = {}
    for key in _hits(title):
        score[key] = score.get(key, 0) + 3
    for cat in categories:
        for key in _hits(cat):
            score[key] = score.get(key, 0) + 2
    for tag in weak_tags:
        for key in _hits(tag):
            score[key] = score.get(key, 0) + 1
    if not score:
        return ["etc"]
    top = max(score.values())
    keep = [k for k, v in score.items() if v >= 2] or [k for k, v in score.items() if v == top]
    order = [f["key"] for f in FIELDS]
    keep.sort(key=lambda k: (-score[k], order.index(k)))
    return keep[:max_fields]


_UNIV = re.compile(r"대학생|대학원생|재학생|휴학생|재학\s*중|학부생|대학\(원\)생")
_GRAD = re.compile(r"졸업\s*예정|졸업자|기졸업|졸업생|취업\s*준비|취준생|미취업|구직자|청년\s*구직")
_ANY = re.compile(r"제한\s*없음|제한없음|누구나|(?:대상|나이|연령|전공)\s*무관|전\s*국민|국민\s*누구|일반\s*국민|대상\s*제한\s*없")
_CAREER = re.compile(r"직장인|재직자|현직자|경력\s*\d|경력직|경력자|이직|주니어|신입\s*[/·및]\s*경력|경력\s*무관")
_YOUTH = re.compile(r"청소년|중학생|고등학생|고교생|초등학생|어린이")


def classify_targets(*texts: str, labels: Iterable[str] = ()) -> list:
    """출처의 대상 라벨 + 본문 문장으로 대상 키를 정합니다."""
    keys: list = []

    def add(k):
        if k not in keys:
            keys.append(k)

    for lb in labels:
        for k in TARGET_ALIASES.get(lb.strip(), []):
            add(k)
    blob = " ".join(t for t in texts if t)
    if _UNIV.search(blob):
        add("univ")
    if _GRAD.search(blob):
        add("grad")
    if _CAREER.search(blob):
        add("career")
    if _YOUTH.search(blob):
        add("youth")
    if _ANY.search(blob) and not keys:
        add("anyone")
    return keys


def is_youth_only(targets: Iterable[str]) -> bool:
    """청소년·어린이만 대상인 공고인지 (취준생·직장인 대상 서비스라 뺌)."""
    t = set(targets)
    return "youth" in t and not (t - {"youth"})


def drop_youth(targets: list) -> list:
    return [t for t in targets if t != "youth"]
