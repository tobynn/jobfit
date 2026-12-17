"""공고 출처 모음. 출처를 추가하려면 base.Source 를 상속해 collect() 를 만들고 ALL 에 넣으세요."""
from .alio import AlioSource
from .base import SourceSkipped
from .jasoseol import JasoseolSource
from .linkareer import LinkareerSource
from .saramin import SaraminSource
from .superookie import SuperookieSource
from .wevity import WevitySource

# 슈퍼루키는 GitHub 서버(해외) 접속을 403으로 막아서 뺐음. 공고 대부분이 링커리어에도 올라옴.
# 한국 IP에서 돌릴 때 다시 쓰려면 아래 목록에 SuperookieSource 를 넣으면 됨.
ALL = [LinkareerSource, JasoseolSource, WevitySource, AlioSource, SaraminSource]

__all__ = ["ALL", "SourceSkipped", "LinkareerSource", "JasoseolSource", "WevitySource", "AlioSource", "SaraminSource", "SuperookieSource"]
