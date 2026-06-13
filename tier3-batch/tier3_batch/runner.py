"""데이터셋별 수집 러너.

설계
- 범위형(index/etf/investor): pykrx 범위 조회(내부에서 730일 자동 분할) → 날짜별 파티션 분할 저장
- 일자형(fut_daily, krx_custom): index_daily가 만든 거래일 캘린더를 따라 하루씩 조회
- 모든 러너는 실패해도 다른 데이터셋에 전염되지 않도록 호출부에서 격리
"""
from __future__ import annotations

import logging
import time

import pandas as pd

from .state import State
from .storage import existing_dates, write_partition

log = logging.getLogger("tier3")


def _ymd(date_iso: str) -> str:
    return date_iso.replace("-", "")


def _iso(date_yyyymmdd: str) -> str:
    d = date_yyyymmdd
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


def _sleep(cfg: dict) -> None:
    time.sleep(float(cfg.get("request_sleep_sec", 0.7)))


def _split_and_write(
    root: str, dataset: str, df: pd.DataFrame, state: State
) -> tuple[int, int]:
    """날짜 인덱스(DatetimeIndex) DF를 일 파티션으로 분할 저장."""
    dates_written, rows_written = 0, 0
    if df is None or df.empty:
        return 0, 0
    for ts, group in df.groupby(df.index):
        date_iso = pd.Timestamp(ts).strftime("%Y-%m-%d")
        if write_partition(root, dataset, date_iso, group):
            dates_written += 1
            rows_written += len(group)
            state.mark(dataset, date_iso)
    return dates_written, rows_written


# ---------------------------------------------------------------- 범위형

def run_index_daily(cfg, state: State, dfrom: str, dto: str) -> list[str]:
    """지수 일봉 수집. 반환값: 거래일 캘린더(다른 러너의 기준)."""
    from pykrx import stock

    ds = "index_daily"
    root = cfg["output_root"]
    frames = []
    for name, ticker in cfg["datasets"][ds]["tickers"].items():
        df = stock.get_index_ohlcv(_ymd(dfrom), _ymd(dto), str(ticker))
        _sleep(cfg)
        if df is not None and not df.empty:
            df = df.copy()
            df["_name"] = name
            frames.append(df)
            log.info("%s/%s: %d rows", ds, name, len(df))
        else:
            log.warning("%s/%s: empty (티커 확인 필요)", ds, name)
    if not frames:
        return []
    merged = pd.concat(frames)
    d, r = _split_and_write(root, ds, merged, state)
    log.info("%s: %d dates / %d rows written", ds, d, r)
    calendar = sorted(
        pd.Timestamp(t).strftime("%Y-%m-%d") for t in frames[0].index.unique()
    )
    return calendar


def run_etf_daily(cfg, state: State, dfrom: str, dto: str) -> None:
    from pykrx import stock

    ds = "etf_daily"
    root = cfg["output_root"]
    frames = []
    for name, ticker in cfg["datasets"][ds]["tickers"].items():
        df = stock.get_etf_ohlcv_by_date(_ymd(dfrom), _ymd(dto), str(ticker))
        _sleep(cfg)
        if df is not None and not df.empty:
            df = df.copy()
            df["_name"] = name
            frames.append(df)
    if frames:
        d, r = _split_and_write(root, ds, pd.concat(frames), state)
        log.info("%s: %d dates / %d rows written", ds, d, r)


def run_etf_deviation(cfg, state: State, dfrom: str, dto: str) -> None:
    from pykrx import stock

    ds = "etf_deviation"
    root = cfg["output_root"]
    frames = []
    for name, ticker in cfg["datasets"][ds]["tickers"].items():
        df = stock.get_etf_price_deviation(_ymd(dfrom), _ymd(dto), str(ticker))
        _sleep(cfg)
        if df is not None and not df.empty:
            df = df.copy()
            df["_name"] = name
            frames.append(df)
    if frames:
        d, r = _split_and_write(root, ds, pd.concat(frames), state)
        log.info("%s: %d dates / %d rows written", ds, d, r)


def run_investor_flow_kospi(cfg, state: State, dfrom: str, dto: str) -> None:
    from pykrx import stock

    ds = "investor_flow_kospi"
    c = cfg["datasets"][ds]
    root = cfg["output_root"]
    df = stock.get_market_trading_value_by_date(
        _ymd(dfrom),
        _ymd(dto),
        c.get("market", "KOSPI"),
        on=c.get("on", "순매수"),
        detail=bool(c.get("detail", True)),
    )
    _sleep(cfg)
    if df is not None and not df.empty:
        d, r = _split_and_write(root, ds, df, state)
        log.info("%s: %d dates / %d rows written", ds, d, r)


# ---------------------------------------------------------------- 일자형

def run_fut_daily(cfg, state: State, calendar: list[str], dfrom: str, dto: str) -> None:
    from pykrx import stock

    ds = "fut_daily"
    root = cfg["output_root"]
    products = cfg["datasets"][ds]["products"]
    last = state.last_done(ds)
    targets = [d for d in calendar if dfrom <= d <= dto and (last is None or d > last)]
    log.info("%s: %d trade dates to fetch", ds, len(targets))
    for i, date_iso in enumerate(targets, 1):
        rows = []
        for name, prod in products.items():
            df = stock.get_future_ohlcv_by_ticker(_ymd(date_iso), prod)
            _sleep(cfg)
            if df is not None and not df.empty:
                df = df.copy()
                df["_prod"] = name
                rows.append(df)
        if rows:
            merged = pd.concat(rows)
            write_partition(root, ds, date_iso, merged)
        state.mark(ds, date_iso)  # 빈 날도 마킹해 재조회 방지
        if i % 50 == 0:
            log.info("%s: %d/%d (%s)", ds, i, len(targets), date_iso)


def run_krx_custom(cfg, state: State, calendar: list[str], dfrom: str, dto: str) -> None:
    from .krx_custom import fetch_custom

    root = cfg["output_root"]
    for key, c in (cfg["datasets"].get("krx_custom") or {}).items():
        if not c.get("enabled") or not c.get("bld"):
            continue
        ds = f"krx_{key}"
        last = state.last_done(ds)
        targets = [
            d for d in calendar if dfrom <= d <= dto and (last is None or d > last)
        ]
        log.info("%s: %d trade dates to fetch", ds, len(targets))
        for date_iso in targets:
            df = fetch_custom(c["bld"], c.get("params") or {}, _ymd(date_iso))
            _sleep(cfg)
            if df is not None and not df.empty:
                write_partition(root, ds, date_iso, df)
            state.mark(ds, date_iso)


def load_calendar_from_disk(cfg) -> list[str]:
    """index_daily를 건너뛸 때 기존 파티션에서 거래일 캘린더 복원."""
    return existing_dates(cfg["output_root"], "index_daily")
