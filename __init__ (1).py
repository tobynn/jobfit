"""공고 출처 모음. 출처를 추가하려면 base.Source 를 상속해 collect() 를 만들고 ALL 에 넣으세요."""
from .alio import AlioSource
from .base import SourceSkipped
from .linkareer import LinkareerSource
from .saramin import SaraminSource
from .superookie import SuperookieSource
from .wevity import WevitySource

ALL = [LinkareerSource, SuperookieSource, WevitySource, AlioSource, SaraminSource]

__all__ = ["ALL", "SourceSkipped", "LinkareerSource", "WevitySource", "AlioSource", "SaraminSource", "SuperookieSource"]
