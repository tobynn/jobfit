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


def _prev_status(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("meta", {}).get("sources", {}) or {}
    except (OSError, ValueError):
        return {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="취업·인턴·공모전·대외활동 공고 수집기")
    ap.add_argument("--out", default="site/data", help="결과 JSON 을 쓸 폴더")
    ap.add_argument("--only", default="", help="쉼표로 구분한 출처 이름만 실행 (예: linkareer,wevity)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    out_dir = Path(args.out)
    data_path = out_dir / "postings.json"
    active = {c.name for c in ALL}
    # 수집 목록에서 뺀 출처(예: 링커리어)의 지난 공고는 더 보여주지 않음
    prev = {k: v for k, v in store.load(data_path).items() if v.source in active}
    prev_status = _prev_status(data_path)
    state_path = out_dir / "state.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    now = datetime.now(tz=KST).isoformat(timespec="minutes")
    today = today_kst()
    only = {s.strip() for s in args.only.split(",") if s.strip()}

    session = PoliteSession()
    fresh, failed, status = {}, set(), {}
    for cls in ALL:
        src = cls()
        if only and src.name not in only:
            continue
        src.state = json.loads(json.dumps(state.get(src.name, {})))  # 실패하면 버리도록 사본으로
        try:
            items = src.collect(session, prev)
            fresh[src.name] = items
            if src.state:
                state[src.name] = src.state
            status[src.name] = {"state": "ok", "count": len(items), "at": now, "last_ok": now}
        except SourceSkipped as e:
            status[src.name] = {"state": "skipped", "message": str(e)}
            log.info("%s 건너뜀: %s", src.name, e)
        except Exception as e:  # 한 출처가 망가져도 나머지는 저장
            failed.add(src.name)
            status[src.name] = {"state": "error", "message": redact(e)[:300], "at": now,
                                "last_ok": prev_status.get(src.name, {}).get("last_ok", "")}
            log.exception("%s 실패", src.name)

    # --only 로 일부만 돌렸을 때 나머지 출처의 지난 상태는 그대로 둠
    for name, st in prev_status.items():
        status.setdefault(name, st)
    status = {k: v for k, v in status.items() if k in {c.name for c in ALL}}

    postings = store.dedupe(store.merge(prev, fresh, failed, today))
    meta = {
        "updated_at": now,
        "total": len(postings),
        "by_sector": dict(Counter(p.sector for p in postings)),
        "by_source": dict(Counter(p.source for p in postings)),
        "sources": status,
        "requests": session.count,
    }
    store.save(data_path, postings, meta)
    state_path.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out_dir / "taxonomy.json").write_text(json.dumps(taxonomy.as_json(), ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("저장 완료: %d건 → %s (요청 %d회)", len(postings), data_path, session.count)

    # 모든 출처가 실패했으면 워크플로가 실패로 보이게
    ran = [s for s in status.values() if s["state"] != "skipped"]
    return 1 if ran and all(s["state"] == "error" for s in ran) else 0


if __name__ == "__main__":
    sys.exit(main())
