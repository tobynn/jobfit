"""모든 출처의 공고를 담는 공통 형식."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Posting:
    id: str                      # "출처:원본ID" (예: linkareer:370541)
    source: str                  # linkareer | wevity | alio | saramin
    sector: str                  # recruit | intern | contest | activity | education
    title: str
    org: str = ""                # 주최·채용 기관
    url: str = ""                # 원문(출처 사이트) 링크
    apply_url: str = ""          # 접수·홈페이지 링크 (있으면)
    start: Optional[str] = None  # 접수 시작일 YYYY-MM-DD
    end: Optional[str] = None    # 접수 마감일 YYYY-MM-DD
    deadline_type: str = "date"  # date | asap(채용 시 마감) | always(상시)
    target_text: str = ""        # 모집 대상 (원문에서 뽑은 문장)
    targets: list = field(default_factory=list)   # 대상 키 (taxonomy.TARGETS)
    headcount: str = ""          # 모집 인원 (예: "20명", "00명" → 빈 값)
    fields: list = field(default_factory=list)    # 관심분야 키 (taxonomy.FIELDS)
    tags: list = field(default_factory=list)      # 출처의 원래 분류명
    org_type: str = ""           # 대기업·공기업·중소기업 등
    employment: str = ""         # 체험형 인턴·채용연계형 인턴·정규직 등
    region: str = ""
    reward: str = ""             # 공모전 상금·혜택
    first_seen: str = ""         # 처음 수집한 날짜
    last_seen: str = ""          # 마지막으로 목록에서 확인한 날짜
    partial: bool = False        # 상세 페이지를 아직 못 열어본 공고 (다음 실행 때 채움)

    def to_dict(self) -> dict:
        d = asdict(self)
        # 빈 값은 빼서 JSON 크기를 줄임
        return {k: v for k, v in d.items() if v not in ("", None, [])}

    @classmethod
    def from_dict(cls, d: dict) -> "Posting":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})
