"""실행: python -m collector [--out site/data] [--only linkareer,wevity]"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import store, taxonomy
from .http import PoliteSession, redact
from .sources import ALL, SourceSkipped
from .textutil import KST, today_kst

log = logging.getLogger("collector")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="취업·인턴·공모전·대외활동 공고 수집기")
    ap.add_argument("--out", default="site/data", help="결과 JSON 을 쓸 폴더")
    ap.add_argument("--only", default="", help="쉼표로 구분한 출처 이름만 실행 (예: linkareer,wevity)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    out_dir = Path(args.out)
    data_path = out_dir / "postings.json"
    prev = store.load(data_path)
    today = today_kst()
    only = {s.strip() for s in args.only.split(",") if s.strip()}

    session = PoliteSession()
    fresh, failed, status = {}, set(), {}
    for cls in ALL:
        src = cls()
        if only and src.name not in only:
            continue
        try:
            items = src.collect(session, prev)
            fresh[src.name] = items
            status[src.name] = {"state": "ok", "count": len(items)}
        except SourceSkipped as e:
            status[src.name] = {"state": "skipped", "message": str(e)}
            log.info("%s 건너뜀: %s", src.name, e)
        except Exception as e:  # 한 출처가 망가져도 나머지는 저장
            failed.add(src.name)
            status[src.name] = {"state": "error", "message": redact(e)[:300]}
            log.exception("%s 실패", src.name)

    postings = store.dedupe(store.merge(prev, fresh, failed, today))
    meta = {
        "updated_at": datetime.now(tz=KST).isoformat(timespec="minutes"),
        "total": len(postings),
        "by_sector": dict(Counter(p.sector for p in postings)),
        "by_source": dict(Counter(p.source for p in postings)),
        "sources": status,
        "requests": session.count,
    }
    store.save(data_path, postings, meta)
    (out_dir / "taxonomy.json").write_text(json.dumps(taxonomy.as_json(), ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("저장 완료: %d건 → %s (요청 %d회)", len(postings), data_path, session.count)

    # 모든 출처가 실패했으면 워크플로가 실패로 보이게
    ran = [s for s in status.values() if s["state"] != "skipped"]
    return 1 if ran and all(s["state"] == "error" for s in ran) else 0


if __name__ == "__main__":
    sys.exit(main())
