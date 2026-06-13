"""파티션 저장: data/<dataset>/date=YYYY-MM-DD/part.parquet

원칙
- 멱등: 같은 (dataset, date) 재실행 시 임시파일 → os.replace 원자적 교체
- PIT: 모든 레코드에 _fetch_ts(수집 시각, UTC)와 _trade_date를 박는다.
  KRX 일별 통계는 사후 정정될 수 있으므로, 언제 받은 값인지가 곧 데이터의 일부다.
"""
from __future__ import annotations

import os
import tempfile
from datetime import datetime, timezone

import pandas as pd


def write_partition(root: str, dataset: str, date_iso: str, df: pd.DataFrame) -> str:
    """date_iso: 'YYYY-MM-DD'. 빈 DF는 쓰지 않고 ''를 반환."""
    if df is None or df.empty:
        return ""
    out_dir = os.path.join(root, dataset, f"date={date_iso}")
    os.makedirs(out_dir, exist_ok=True)

    out = df.copy()
    out["_fetch_ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out["_trade_date"] = date_iso

    final_path = os.path.join(out_dir, "part.parquet")
    fd, tmp_path = tempfile.mkstemp(dir=out_dir, suffix=".parquet.tmp")
    os.close(fd)
    try:
        out.to_parquet(tmp_path, index=True)
        os.replace(tmp_path, final_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    return final_path


def existing_dates(root: str, dataset: str) -> list[str]:
    """이미 적재된 파티션 날짜 목록 (YYYY-MM-DD, 오름차순)."""
    base = os.path.join(root, dataset)
    if not os.path.isdir(base):
        return []
    dates = []
    for name in os.listdir(base):
        if name.startswith("date=") and os.path.exists(
            os.path.join(base, name, "part.parquet")
        ):
            dates.append(name.split("=", 1)[1])
    return sorted(dates)
