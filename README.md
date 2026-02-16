# 미국 주식/ETF 멀티팩터 스크리닝 시스템

S&P 500, NASDAQ 100, S&P 400 구성 종목 및 미국 상장 ETF를 대상으로 다양한 팩터를 종합 분석하여 투자 후보를 추천하는 시스템입니다.

## 주요 특징

- **다중 팩터 분석**: 모멘텀, 리스크, 밸류에이션, 펀더멘털 등 주식 19개 / ETF 12개 팩터 종합
- **병렬 처리**: ThreadPoolExecutor를 통한 빠른 데이터 수집
- **자동 저장**: 분석 결과 자동 저장 (타임스탬프 포함)
- **로깅 시스템**: 상세한 실행 로그 및 에러 추적
- **모듈화**: 재사용 가능한 공통 모듈 구조

## 프로젝트 구조

```
us_stock/
├── config.py                    # 설정값 (가중치, 임계값 등)
├── utils.py                     # 공통 유틸리티 함수
├── data_fetcher.py             # yfinance 데이터 수집
├── etf_utils.py                # ETF 관련 유틸리티
├── test_daily_refactored.py    # 개별 주식 스크리닝 (리팩토링)
├── test_etf_refactored.py      # ETF 스크리닝 (리팩토링)
├── test_daily.py               # 개별 주식 스크리닝 (원본)
├── test_etf.py                 # ETF 스크리닝 (원본)
├── results/                    # 결과 파일 저장 디렉토리
└── requirements.txt            # 의존성 패키지
```

## 설치

```bash
# 가상환경 생성 (선택)

python -m venv .venv
.venv\Scripts\activate  # Windows
# source .venv/bin/activate  # Linux/Mac

# 의존성 설치
pip install -r requirements.txt
```

## 사용법

### 개별 주식 스크리닝

```bash
python test_daily_refactored.py
```

**분석 대상**: S&P 500 + NASDAQ 100 + S&P 400 (약 900개 종목)

**출력 예시**:
```
=== 데일리 멀티팩터 추천 Top 30 (S&P500 + NASDAQ100 + S&P400) ===
rank  티커  회사명           multi_score  현재가  ...
1     AAPL  Apple Inc.       125.43      185.23  ...
2     MSFT  Microsoft Corp.  132.56      412.34  ...
```

### ETF 스크리닝

```bash
python test_etf_refactored.py
```

**분석 대상**: NYSE, NASDAQ, ARCA, BATS, AMEX 상장 ETF

**출력 예시**:
```
=== ETF 멀티팩터 Top 30 (거래대금: 만 달러 단위) ===
rank  티커  ETF명                    multi_score  현재가  ...
1     SPY   SPDR S&P 500 ETF Trust   98.76       485.23  ...
2     QQQ   Invesco QQQ Trust        102.34      425.67  ...
```

## 분석 팩터

### 모멘텀 지표
- **1주 수익률**: 최근 5일 수익률
- **3개월 수익률**: 최근 63일 수익률
- **1년 수익률**: 연간 수익률

### 리스크/기술적 지표
- **20일 변동성**: 표준편차 기반 가격 변동성
- **RSI**: Relative Strength Index (과매수/과매도)
- **거래량 변화율**: 최근 수급 변화
- **52주 고가 근접도** (주식): 현재가 / 52주 최고가
- **MDD**: 최대 낙폭 (Maximum Drawdown)
- **베타** (주식): 시장 대비 변동성

### 밸류에이션/펀더멘털 (주식만)
- **PER**: Price-to-Earnings Ratio
- **PBR**: Price-to-Book Ratio
- **EPS 성장률**: 분기 실적 성장률
- **매출 성장률**: Revenue Growth
- **순이익률**: Profit Margins
- **ROE**: 자기자본이익률
- **부채비율**: Debt-to-Equity Ratio
- **FCF 수익률**: Free Cash Flow Yield

### ETF 전용
- **운용 보수**: Expense Ratio
- **AUM**: 운용자산 규모

### 기타
- **배당수익률**: TTM 기준 배당수익률
- **5년 수익률**: 장기 추세
- **5년 우상향**: 선형 회귀 분석 (R² ≥ 0.15)

## 설정 커스터마이징

`config.py`에서 다음 항목을 조정할 수 있습니다:

```python
# 필터링 조건
MIN_DOLLAR_VOL_20_STOCK = 100_000_000  # 최소 거래대금 (주식)
MIN_DOLLAR_VOL_20_ETF = 50_000_000     # 최소 거래대금 (ETF)

# 팩터 가중치
WEIGHTS_STOCK = {
    'rank_1w': 0.10,      # 1주 수익률 가중치
    'rank_3m': 0.18,      # 3개월 수익률 가중치
    # ... 기타 팩터
}

# 병렬 처리
MAX_WORKERS = 8  # 동시 처리 스레드 수

# 결과 저장
AUTO_SAVE_RESULTS = True  # 자동 저장 활성화
RESULTS_DIR = "results"   # 저장 디렉토리
```

## 결과 파일

분석 결과는 `results/` 디렉토리에 CSV 형식으로 저장됩니다:

- `daily_top30_YYYYMMDD_HHMMSS.csv`: 개별 주식 결과
- `etf_top30_YYYYMMDD_HHMMSS.csv`: ETF 결과

## 주요 개선사항 (리팩토링 버전)

### 원본 대비 개선점

1. **코드 모듈화**
   - 중복 코드 제거 (DRY 원칙)
   - 공통 유틸리티 분리
   - 설정값 중앙화

2. **에러 처리 강화**
   - 구체적인 예외 타입 처리
   - 상세한 로그 메시지
   - 에러 추적 가능

3. **성능 향상**
   - 개별 주식 분석에 병렬 처리 추가
   - 효율적인 데이터 수집

4. **로깅 시스템**
   - print() → logging 모듈
   - 진행률 표시
   - 디버그 정보 제공

5. **타입 안정성**
   - 타입 힌팅 추가
   - IDE 자동완성 지원

6. **자동 저장**
   - 결과 자동 저장 (타임스탬프)
   - UTF-8 BOM 인코딩 (Excel 호환)

## 의존성

주요 패키지:
- `yfinance`: Yahoo Finance 데이터 수집
- `pandas`: 데이터 분석
- `numpy`: 수치 계산
- `requests`: HTTP 요청
- `beautifulsoup4`: HTML 파싱

전체 목록은 `requirements.txt` 참조

## 주의사항

- **데이터 출처**: Yahoo Finance API 사용 (무료)
- **실행 시간**: 전체 종목 분석 시 5-15분 소요 (인터넷 속도에 따라 다름)
- **API 제한**: yfinance는 비공식 API이므로 과도한 요청 시 차단될 수 있음
- **투자 조언 아님**: 본 시스템은 참고용이며, 투자 결정은 본인의 판단과 책임하에 하시기 바랍니다

## 문제 해결

### Wikipedia 스크래핑 실패
```
RuntimeError: read_html 실패
```
→ 네트워크 문제 또는 Wikipedia 구조 변경. 재시도하거나 config.py의 `WIKI_RETRIES` 증가

### yfinance 데이터 수집 실패
```
yfinance history 최종 실패
```
→ 일시적인 API 문제. 잠시 후 재시도하거나 `YF_RETRIES` 증가

### 메모리 부족
→ `MAX_WORKERS` 값을 줄여서 동시 처리 스레드 수 감소

## 라이센스

이 프로젝트는 개인 투자 분석 용도로 작성되었습니다.

## 기여

버그 리포트 및 개선 제안 환영합니다.

## 변경 이력

### v2.0 (리팩토링)
- 코드 모듈화 및 재구조화
- 로깅 시스템 추가
- 병렬 처리 추가
- 에러 처리 개선
- 자동 저장 기능

### v1.0 (원본)
- 기본 멀티팩터 분석 기능
- 순차 처리
