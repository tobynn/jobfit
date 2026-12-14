from __future__ import annotations

from ..model import Posting


class SourceSkipped(Exception):
    """키가 없는 등 이유로 이번 실행에서 건너뛴 출처."""


class Source:
    name = ""

    def collect(self, session, prev: dict) -> list:
        """prev: 지난번 결과 {id: Posting}. 이번에 목록에서 확인한 공고 목록을 돌려줍니다."""
        raise NotImplementedError

    # 지난번에 상세까지 받아 둔 공고면 그걸 재사용
    @staticmethod
    def reuse(prev: dict, pid: str):
        p = prev.get(pid)
        if p is not None and not p.partial:
            return Posting.from_dict(p.to_dict())
        return None
