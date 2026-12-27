"""공고 출처 모음. 출처를 추가하려면 base.Source 를 상속해 collect() 를 만들고 ALL 에 넣으세요."""
from .alio import AlioSource
from .base import SourceSkipped
from .jasoseol import JasoseolSource
from .jobaba import JobabaSource
from .linkareer import LinkareerSource
from .narail import NarailSource
from .saramin import SaraminSource
from .superookie import SuperookieSource
from .wevity import WevitySource

# 공식 API(잡알리오·나라일터)와 약관에 자동 수집 금지 조항이 없는 위비티만 수집함.
# 링커리어는 약관(제39조 제2호)이 자동 수집을 금지해서 수집을 끄고 사이트에 링크만 둠.
# 잡아바(경기)는 공고가 경기도에만 몰려서 뺐고, 슈퍼루키·자소설닷컴은 GitHub 서버에서 403으로 막혀서,
# 사람인은 API 승인이 안 나서 뺐음. (모두 코드와 테스트는 남겨 둠)
ALL = [AlioSource, NarailSource, WevitySource]

__all__ = ["ALL", "SourceSkipped", "LinkareerSource", "JasoseolSource", "WevitySource", "AlioSource", "SaraminSource", "SuperookieSource", "NarailSource", "JobabaSource"]
