"""사용법
  python -m tier3_batch backfill                       # backfill_start부터 오늘까지
  python -m tier3_batch backfill --from 2020-01-02 --to 2024-12-30
  python -m tier3_batch backfill --only fut_daily      # 특정 데이터셋만
  python -m tier3_batch daily                          # 최근 7일 갱신 (정정치 흡수)

사전 조건: KRX_ID / KRX_PW 환경변수 (data.krx.go.kr 무료 회원)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

import yaml

from . import runner
from .state import State

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
)
log = logging.getLogger("tier3")

RANGE_RUNNERS = {
    "index_daily": runner.run_index_daily,
    "etf_daily": runner.run_etf_daily,
    "etf_deviation": runner.run_etf_deviation,
    "investor_flow_kospi": runner.run_investor_flow_kospi,
}
DATE_RUNNERS = {
    "fut_daily": runner.run_fut_daily,
    "krx_custom": runner.run_krx_custom,
}


def main() -> int:
    p = argparse.ArgumentParser(prog="tier3_batch")
    p.add_argument("mode", choices=["backfill", "daily"])
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--from", dest="dfrom")
    p.add_argument("--to", dest="dto")
    p.add_argument("--only", help="쉼표로 구분한 데이터셋 이름")
    args = p.parse_args()

    if not (os.environ.get("KRX_ID") and os.environ.get("KRX_PW")):
        log.warning("KRX_ID/KRX_PW 미설정 — data.krx.go.kr 회원 계정 필요. "
                    "조회가 거부되면 가입 후 환경변수를 설정하세요.")

    with open(args.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    today = date.today().isoformat()
    if args.mode == "daily":
        dfrom = (date.today() - timedelta(days=7)).isoformat()
        dto = today
    else:
        dfrom = args.dfrom or cfg.get("backfill_start", "2018-01-02")
        dto = args.dto or today

    only = set(args.only.split(",")) if args.only else None

    def selected(name: str) -> bool:
        c = cfg["datasets"].get(name)
        if name == "krx_custom":
            enabled = bool(c) and any(v.get("enabled") for v in c.values())
        else:
            enabled = bool(c) and c.get("enabled", False)
        return enabled and (only is None or name in only)

    state = State(os.path.join(cfg["output_root"], "_state.json"))
    summary: dict[str, str] = {}

    # 1) 캘린더 소스인 index_daily 먼저
    calendar: list[str] = []
    if selected("index_daily"):
        try:
            calendar = runner.run_index_daily(cfg, state, dfrom, dto)
            summary["index_daily"] = "ok"
        except Exception as e:  # noqa: BLE001 — 데이터셋 간 격리
            log.exception("index_daily failed")
            summary["index_daily"] = f"error: {e}"
    if not calendar:
        calendar = runner.load_calendar_from_disk(cfg)
        if calendar:
            log.info("calendar restored from disk: %d dates", len(calendar))

    # 2) 나머지 범위형
    for name in ("etf_daily", "etf_deviation", "investor_flow_kospi"):
        if not selected(name):
            continue
        try:
            RANGE_RUNNERS[name](cfg, state, dfrom, dto)
            summary[name] = "ok"
        except Exception as e:  # noqa: BLE001
            log.exception("%s failed", name)
            summary[name] = f"error: {e}"

    # 3) 일자형 (거래일 캘린더 필요)
    if not calendar:
        log.error("거래일 캘린더 없음 — index_daily를 먼저 수집하세요")
    else:
        for name in ("fut_daily", "krx_custom"):
            if not selected(name):
                continue
            try:
                DATE_RUNNERS[name](cfg, state, calendar, dfrom, dto)
                summary[name] = "ok"
            except Exception as e:  # noqa: BLE001
                log.exception("%s failed", name)
                summary[name] = f"error: {e}"

    # 실행 리포트
    report = {
        "run_ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": args.mode,
        "range": [dfrom, dto],
        "summary": summary,
        "state": state.data,
    }
    rep_dir = os.path.join(cfg["output_root"], "_runs")
    os.makedirs(rep_dir, exist_ok=True)
    rep_path = os.path.join(
        rep_dir, f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    with open(rep_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    log.info("run report: %s", rep_path)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if all(v == "ok" for v in summary.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
