# tier3-batch — KRX 일 배치 수집기 (Phase W / W1)

청사진의 Tier 3 데이터셋(KRX 일별 확정치)을 수집한다. 증권사 계좌 불필요.

## 1. 사전 준비

```bash
pip install -r requirements.txt
```

**KRX 정보데이터시스템 계정 (필수일 수 있음)**: pykrx 1.2.8부터 KRX 로그인을 지원/요구한다.
[data.krx.go.kr](https://data.krx.go.kr) 무료 회원 가입 후:

```bash
export KRX_ID="아이디"
export KRX_PW="비밀번호"
```

> 미설정 시 경고가 뜨고, 조회가 거부되면 그때 가입해도 된다 (일부 통계는 비로그인 허용일 수 있음 — 실측으로 확인).

## 2. 실행 전 검증 한 가지

지수 티커가 맞는지 확인 (코스피200 = "1028" 가정):

```python
from pykrx import stock
print(stock.get_index_ticker_name("1028"))  # '코스피 200' 이어야 함
```

다르면 `stock.get_index_ticker_list()`로 찾아서 `config.yaml` 수정.

## 3. 백필 실행

```bash
# 1단계: 지수만 먼저 (거래일 캘린더 생성, 수 분 내 완료)
python -m tier3_batch backfill --only index_daily

# 2단계: 나머지 범위형 (ETF, 괴리율, 투자자별)
python -m tier3_batch backfill --only etf_daily,etf_deviation,investor_flow_kospi

# 3단계: 선물 일별 전종목 (거래일×상품별 호출이라 가장 오래 걸림)
#   2018년부터 약 2,000 거래일 × 3상품 × 0.7초 ≈ 70~80분. 방치하면 됨.
python -m tier3_batch backfill --only fut_daily
```

- 중단돼도 안전: `data/_state.json` 워터마크에서 이어서 재개됨
- 같은 날짜 재실행은 원자적 덮어쓰기 (멱등)
- 실행 결과는 `data/_runs/run_*.json`에 기록

## 4. 매일 갱신 (수동 또는 cron/작업 스케줄러)

```bash
python -m tier3_batch daily   # 최근 7일 재수집 — KRX 사후 정정치도 흡수
```

KRX 일별 통계는 장 마감 후 저녁에 확정되므로 20시 이후 실행 권장.

## 5. 선물 투자자별 수급 / OI 추가하기 (krx_custom)

pykrx가 함수로 제공하지 않는 화면은 bld 코드로 직접 수집할 수 있다:

1. data.krx.go.kr 접속 → 원하는 통계 화면 열기 (예: 파생상품 → 거래실적 → 투자자별 거래실적)
2. 브라우저 개발자도구(F12) → Network 탭 → 화면에서 "조회" 클릭
3. `getJsonData.cmd` 요청 선택 → Payload(폼데이터)에서 `bld` 값과 파라미터 확인
4. `config.yaml`의 `krx_custom.fut_investor`에 bld와 params 기입, 날짜 자리는 `"{date}"`, `enabled: true`
5. `python -m tier3_batch backfill --only krx_custom`

## 6. 데이터 위치와 읽기

```
data/<dataset>/date=YYYY-MM-DD/part.parquet
```

DuckDB로 바로 리서치 가능:

```python
import duckdb
con = duckdb.connect()
df = con.sql("""
  select * from read_parquet('data/fut_daily/date=*/part.parquet')
  where _prod = 'k200'
""").df()
```

모든 레코드에 `_fetch_ts`(수집 시각, UTC)와 `_trade_date`가 박혀 있다 — point-in-time 규약.

## 7. 알려진 한계 / 확인 포인트

- **선물 일별 시세에 미결제약정(OI) 없음** (pykrx 반환 컬럼: 시가/고가/저가/종가/현물가/거래량/거래대금). OI는 krx_custom으로 해당 통계 화면을 붙이거나, KIS API(검증 항목 V-08)로 확보
- **선물 투자자별 수급도 pykrx 미지원** → krx_custom 경로 (위 5절)
- fut_daily에 **야간 세션 행이 "(야간)"으로 포함되는지** 백필 후 종목명으로 확인할 것 (2025-06 야간시장 개장 이후 구간)
- fut_daily는 월물·스프레드 전부 저장함 — 필터링은 리서치 단계에서 (원본은 넓게 보존)
- 요청 간격 0.7초는 KRX 서버 예의 차원. 더 줄이지 말 것
