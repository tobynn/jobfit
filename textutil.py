"""공고 본문에서 '모집 대상', '모집 인원' 같은 값을 뽑아내는 도우미."""
from __future__ import annotations

import html as htmllib
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from bs4 import BeautifulSoup

KST = timezone(timedelta(hours=9))

_BLOCK_TAGS = re.compile(r"</(p|div|li|h[1-6]|tr)>|<br\s*/?>", re.I)


def html_to_text(raw: str) -> str:
    """HTML 본문을 줄 단위 평문으로 바꿉니다."""
    if not raw:
        return ""
    raw = _BLOCK_TAGS.sub(lambda m: m.group(0) + "\n", raw)
    text = BeautifulSoup(raw, "html.parser").get_text()
    text = htmllib.unescape(text).replace("​", "").replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def clean(s) -> str:
    if s is None:
        return ""
    s = htmllib.unescape(str(s)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


# '모집대상: ...', '■ 모집 대상\n- ...', '[지원자격] ...' 같은 줄을 찾습니다.
_TARGET_LABELS = r"(?:모집|지원|참가|응모|신청|참여|선발|공모)\s*(?:대상|자격)|응시\s*자격|참가\s*조건"
_COUNT_LABELS = r"(?:모집|선발|채용|참가|공모)\s*(?:인원|규모|예정\s*인원)"
_BULLET = r"[\s\-–—·•*■□▶▷○●◆◇※>\]\)\[\(:：]*"


def _value_after_label(text: str, label_pat: str, max_len: int = 140) -> str:
    if not text:
        return ""
    pat = re.compile(rf"(?:^|\n)[^\n]{{0,8}}?(?:{label_pat})[^\n:：]{{0,6}}?(?:[:：]|\]|\)|\n|\s-\s)(?P<rest>[^\n]*)(?P<next>\n[^\n]*)?")
    m = pat.search(text)
    if not m:
        return ""
    val = re.sub(rf"^{_BULLET}", "", m.group("rest") or "").strip()
    if len(val) < 2 and m.group("next"):
        val = re.sub(rf"^{_BULLET}", "", m.group("next")).strip()
    val = clean(val)
    if len(val) > max_len:
        val = val[: max_len - 1].rstrip() + "…"
    return val


def extract_target(text: str) -> str:
    return _value_after_label(text, _TARGET_LABELS)


_ZERO_COUNT = re.compile(r"^0+\s*명")


def normalize_headcount(val: str) -> str:
    """'00명', '0명' 같은 자리표시는 빈 값으로, 숫자만 있으면 '명'을 붙입니다."""
    val = clean(val)
    if not val:
        return ""
    if re.fullmatch(r"0+", val) or _ZERO_COUNT.match(val) or "OO명" in val.upper() or "○○" in val:
        return ""
    if re.fullmatch(r"\d+", val):
        return f"{int(val)}명"
    return val


def extract_headcount(text: str) -> str:
    val = _value_after_label(text, _COUNT_LABELS, max_len=60)
    if val:
        m = re.search(r"((?:총\s*)?\d[\d,]*\s*(?:명|팀)(?:\s*(?:내외|이내|이상|가량|정도|안팎))?)", val)
        if m:
            return normalize_headcount(m.group(1))
        if re.search(r"0{2,}\s*명|O{2,}\s*명|○{2,}", val, re.I):
            return ""
        return normalize_headcount(val) if len(val) <= 30 and re.search(r"\d|명|팀|무관|제한", val) else ""
    # 라벨이 없으면 '...대학원생 30명' 처럼 대상 문장 끝의 인원을 봅니다.
    tgt = extract_target(text)
    m = re.search(r"(\d[\d,]*\s*(?:명|팀)(?:\s*(?:내외|이내|가량|정도))?)", tgt)
    return normalize_headcount(m.group(1)) if m else ""


def ms_to_date(ms) -> Optional[str]:
    if ms in (None, "", 0):
        return None
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=KST).strftime("%Y-%m-%d")
    except (ValueError, OverflowError, OSError):
        return None


def ymd(s) -> Optional[str]:
    """'20261228', '2026-12-28', '2026.12.28' → '2026-12-28'"""
    if not s:
        return None
    m = re.search(r"(20\d{2})[.\-/]?\s*(\d{1,2})[.\-/]?\s*(\d{1,2})", str(s))
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    try:
        return datetime(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


def today_kst() -> str:
    return datetime.now(tz=KST).strftime("%Y-%m-%d")


def norm_title(s: str) -> str:
    """중복 판별용 제목 정규화: 괄호 속 머리말, 공백, 기호 제거."""
    s = clean(s).lower()
    s = re.sub(r"^\s*(\[[^\]]*\]\s*|\([^)]*\)\s*|【[^】]*】\s*)+", "", s)
    s = re.sub(r"20\d{2}\s*년?", "", s)
    return re.sub(r"[^0-9a-z가-힣]", "", s)
