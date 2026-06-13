"""네트워크 없이 검증 가능한 핵심 로직 테스트: 저장 멱등성, 상태, 파티션 분할."""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tier3_batch.state import State
from tier3_batch.storage import existing_dates, write_partition
from tier3_batch.runner import _split_and_write


def test_write_partition_idempotent(tmp_path):
    root = str(tmp_path)
    df = pd.DataFrame({"close": [100.0, 101.0]}, index=["A", "B"])
    p1 = write_partition(root, "fut_daily", "2026-06-12", df)
    assert os.path.exists(p1)
    df2 = pd.DataFrame({"close": [200.0]}, index=["A"])
    p2 = write_partition(root, "fut_daily", "2026-06-12", df2)
    assert p1 == p2
    back = pd.read_parquet(p2)
    assert len(back) == 1 and back["close"].iloc[0] == 200.0
    assert "_fetch_ts" in back.columns and "_trade_date" in back.columns
    assert not [f for f in os.listdir(os.path.dirname(p2)) if f.endswith(".tmp")]


def test_empty_df_not_written(tmp_path):
    assert write_partition(str(tmp_path), "x", "2026-06-12", pd.DataFrame()) == ""
    assert existing_dates(str(tmp_path), "x") == []


def test_state_watermark(tmp_path):
    sp = str(tmp_path / "_state.json")
    s = State(sp)
    s.mark("fut_daily", "2026-06-10")
    s.mark("fut_daily", "2026-06-09")  # 과거로는 후퇴하지 않음
    assert s.last_done("fut_daily") == "2026-06-10"
    s2 = State(sp)  # 재로드
    assert s2.last_done("fut_daily") == "2026-06-10"


def test_split_and_write_by_date(tmp_path):
    root = str(tmp_path)
    idx = pd.to_datetime(["2026-06-11", "2026-06-11", "2026-06-12"])
    df = pd.DataFrame({"v": [1, 2, 3], "_name": ["a", "b", "a"]}, index=idx)
    s = State(str(tmp_path / "_state.json"))
    dates, rows = _split_and_write(root, "index_daily", df, s)
    assert (dates, rows) == (2, 3)
    assert existing_dates(root, "index_daily") == ["2026-06-11", "2026-06-12"]
    assert s.last_done("index_daily") == "2026-06-12"
