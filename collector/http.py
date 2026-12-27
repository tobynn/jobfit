"""사이트에 부담을 주지 않는 HTTP 클라이언트 (요청 간격 · 재시도 · robots.txt 확인)."""
from __future__ import annotations

import logging
import re
import time
import urllib.robotparser
from urllib.parse import urlsplit

import requests

from . import settings

log = logging.getLogger(__name__)


class FetchError(Exception):
    pass


# 공공데이터포털 serviceKey, 사람인 access-key, 경기데이터드림 KEY 등 주소에 붙는 키를 모두 가림
_SECRET = re.compile(r"((?:^|[?&\s])(?:serviceKey|access-key|access_key|api_?key|key)=)[^&\s'\")]+", re.I)


def redact(s) -> str:
    """오류 메시지에 API 키가 찍히지 않게 가립니다."""
    return _SECRET.sub(r"\1***", str(s))


class PoliteSession:
    def __init__(self, delay: float = settings.REQUEST_DELAY_SEC, timeout: float = 20, retries: int = 2):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": settings.USER_AGENT,
            "Accept-Language": "ko-KR,ko;q=0.9",
        })
        self.delay = delay
        self.timeout = timeout
        self.retries = retries
        self._last: dict = {}
        self._robots: dict = {}
        self.count = 0

    def _wait(self, host: str):
        gap = time.monotonic() - self._last.get(host, 0)
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last[host] = time.monotonic()

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.s.get(base + "/robots.txt", timeout=self.timeout)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except requests.RequestException:
                rp.parse([])
            self._robots[base] = rp
        return self._robots[base].can_fetch(settings.USER_AGENT, url)

    def get(self, url: str, *, params=None, check_robots: bool = True, timeout=None, retries=None, backoff: float = 2, **kw) -> requests.Response:
        if check_robots and not self.allowed(url):
            raise FetchError(f"robots.txt가 허용하지 않는 주소: {url}")
        host = urlsplit(url).netloc
        last_err = None
        tries = (self.retries if retries is None else retries) + 1
        for attempt in range(tries):
            self._wait(host)
            try:
                r = self.s.get(url, params=params, timeout=timeout or self.timeout, **kw)
                self.count += 1
                if r.status_code in (429, 500, 502, 503, 504):
                    raise FetchError(f"HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise FetchError(f"HTTP {r.status_code}: {url}")
                return r
            except (requests.RequestException, FetchError) as e:
                last_err = e
                if isinstance(e, FetchError) and "HTTP 4" in str(e) and "429" not in str(e):
                    break
                if attempt < tries - 1:
                    time.sleep(backoff * (attempt + 1))
        raise FetchError(redact(f"{url} 요청 실패: {last_err}"))
