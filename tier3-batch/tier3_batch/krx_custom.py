"""pykrx가 함수로 감싸지 않은 KRX 정보데이터시스템 통계를 bld 코드로 직접 조회.

pykrx의 KrxWebIo(세션·로그인·요청 처리)를 그대로 상속하므로
KRX_ID/KRX_PW 환경변수 로그인과 요청 규약을 동일하게 따른다.

bld 코드 찾는 법은 config.yaml의 krx_custom 주석 참조.
"""
from __future__ import annotations

import pandas as pd
from pykrx.website.krx.krxio import KrxWebIo


class CustomStat(KrxWebIo):
    def __init__(self, bld: str):
        self._bld = bld
        super().__init__()

    @property
    def bld(self) -> str:  # type: ignore[override]
        return self._bld

    def fetch(self, **params) -> pd.DataFrame:
        data = self.read(**params)
        if hasattr(data, "json"):  # 단일 요청이면 Response 객체일 수 있음
            data = data.json()
        for key in ("output", "OutBlock_1", "block1"):
            if isinstance(data, dict) and key in data:
                return pd.DataFrame(data[key])
        return pd.DataFrame()


def fetch_custom(bld: str, params: dict, date_yyyymmdd: str) -> pd.DataFrame:
    """params 안의 '{date}' 플레이스홀더를 거래일로 치환해 조회."""
    resolved = {
        k: (v.replace("{date}", date_yyyymmdd) if isinstance(v, str) else v)
        for k, v in params.items()
    }
    return CustomStat(bld).fetch(**resolved)
