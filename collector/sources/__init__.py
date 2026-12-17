"""공고 출처 모음. 출처를 추가하려면 base.Source 를 상속해 collect() 를 만들고 ALL 에 넣으세요."""
from .alio import AlioSource
from .base import SourceSkipped
from .jasoseol import JasoseolSource
from .linkareer import LinkareerSource
from .saramin import SaraminSource
from .superookie import SuperookieSource
from .wevity import WevitySource

# 슈퍼루키·자소설닷컴은 GitHub 서버에서 접속하면 403으로 막혀서 뺐음 (코드와 테스트는 남겨 둠).
# 한국 IP의 컴퓨터에서 돌릴 때 다시 쓰려면 아래 목록에 SuperookieSource, JasoseolSource 를 넣으면 됨.
ALL = [LinkareerSource, WevitySource, AlioSource, SaraminSource]

__all__ = ["ALL", "SourceSkipped", "LinkareerSource", "JasoseolSource", "WevitySource", "AlioSource", "SaraminSource", "SuperookieSource"]
