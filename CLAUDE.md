# CLAUDE.md

이 파일은 Claude Code (claude.ai/code)가 이 저장소에서 작업할 때 참고하는 안내서입니다.

## 프로젝트 개요

미국 주식/ETF 멀티팩터 스크리닝 시스템. S&P 500, NASDAQ 100, S&P 400 종목과 미국 상장 ETF를 정량적 멀티팩터 점수로 분석하여 투자 후보를 선별한다. 결과는 Top 30 순위를 타임스탬프가 포함된 CSV 파일로 저장한다.

언어: Python 3. 주요 데이터 소스: yfinance (Yahoo Finance). 종목 목록은 Wikipedia에서 스크래핑.

## 실행 명령어

```bash
# 의존성 설치
pip install -r requirements.txt

# 주식 스크리닝 실행 (~5-6분, 약 900개 종목 분석)
python test_daily_refactored.py

# ETF 스크리닝 실행 (~10분)
python test_etf_refactored.py

# 스모크 테스트 실행 (<10초)
python test_smoke.py
```

결과는 `results/` 폴더에 `daily_top30_YYYYMMDD_HHMMSS.csv` 또는 `etf_top30_YYYYMMDD_HHMMSS.csv` 형식으로 저장된다 (엑셀 호환을 위해 UTF-8-BOM 인코딩). CSV 첫 줄은 한줄요약, 두 번째 줄은 Claude API 기반 AI 시장 코멘트(`# AI코멘트: ...`), 이후 데이터 행이 이어진다. API 키 미설정 시 AI 코멘트 줄은 생략된다.

## 아키텍처

**모듈 의존성 구조:**
```
config.py ──────────────────────────────────┐
utils.py (config 임포트) ──────────────────┤
data_fetcher.py (config 임포트) ───────────┤
etf_utils.py (config 임포트) ──────────────┤
ai_comment.py (config 임포트) ─────────────┤
                                            ▼
test_daily_refactored.py (위 모듈 전체 임포트)
test_etf_refactored.py   (위 모듈 전체 임포트)
```

- **config.py** — 모든 상수 관리: 팩터 가중치, 임계값, API 설정, 스레드 수. 다른 곳에 값을 하드코딩하지 말 것.
- **utils.py** — 공통 유틸리티: RSI 계산(Wilder 방식), 선형회귀 기반 상승추세 판별, Wikipedia 테이블 스크래핑(재시도/폴백), 멀티팩터 점수 계산, 종목 목록 로더(S&P 500/NASDAQ 100/S&P 400).
- **data_fetcher.py** — 스레드 안전한 yfinance 데이터 수집. `RateLimiter` 클래스로 호출 속도 제한, 지수 백오프 재시도, 배당수익률 추출(TTM 우선, info 필드 폴백), SPY 기준 수익률 조회.
- **etf_utils.py** — Wikipedia에서 ETF 목록 스크래핑(일반 텍스트 파싱), 레버리지/인버스 ETF 필터링(티커 힌트 및 정규식 패턴).
- **test_daily_refactored.py** — 주식 스크리닝 메인 스크립트. `yf.download()`로 일괄 배치 다운로드 후 개별 종목 병렬 분석(ThreadPoolExecutor, 8 워커). 19개 팩터 점수 산출.
- **test_etf_refactored.py** — ETF 스크리닝 메인 스크립트. 개별 ETF별 `fetch_history_with_retry()`로 데이터 수집 후 병렬 분석. 12개 팩터 점수 산출. (배치 다운로드 미사용)
- **ai_comment.py** — Claude API 기반 시장 요약 코멘트 생성. `generate_market_summary()`로 Top30 데이터에서 섹터/테마 분포, 수익률 트렌드를 분석하여 한국어 1-2문장 요약 생성. `.env`에서 `ANTHROPIC_API_KEY` 로드(python-dotenv). 키 미설정 또는 API 실패 시 빈 문자열 반환(graceful degradation).
- **test_smoke.py** — 스모크 테스트. `fix_symbol`, `rsi`, `uptrend_by_regression`, `calculate_mdd`, `fetch_history_with_retry` 기본 동작 검증.

## 멀티팩터 점수 산출

점수가 낮을수록 순위가 높다. 산출 공식: `score = Σ(rank_i × weight_i) - uptrend_bonus`

**주식 팩터 (19개):** 1주/3개월/1년 수익률, 20일 변동성, RSI 60 이격도, 거래량 변화율, PER, PBR, 배당수익률, EPS 성장률, 매출 성장률, 이익률, 5년 수익률, 52주 고가 근접도, MDD, ROE, 부채비율, FCF 수익률, 베타. 가중치는 `config.WEIGHTS_STOCK` 참조.

**ETF 팩터 (12개):** 1주/3개월/1년 수익률, 20일 변동성, RSI 60 이격도, 거래량 변화율, 평균 거래대금, 5년 수익률, 배당수익률, MDD, 운용 보수, AUM. 가중치는 `config.WEIGHTS_ETF` 참조.

누락된 팩터는 자동으로 제외되고 가중치가 동적으로 재정규화된다 (WEIGHTS_STOCK 원본 합계는 1.51, WEIGHTS_ETF는 1.16이지만 정규화로 1.0이 됨).

**상승추세 보너스 (주식 vs ETF 차이):**
- 주식: 5년 수익률 >30% AND 선형회귀 R²≥0.15 AND 양의 기울기일 때 적용 (`uptrend_by_regression()` 사용)
- ETF: 5년 수익률 >30% 초과 여부만 체크 (회귀분석 미사용)

## 주요 규칙

- **심볼 형식:** 주식 스크리닝에서 yfinance 호출 전 점(.)을 하이픈(-)으로 변환 (`BRK.B` → `BRK-B`). `utils.fix_symbol()` 사용. ETF 스크리닝에서는 미사용.
- **거래일 상수:** 주 5일(`TRADING_DAYS_PER_WEEK`), 분기 63일(`TRADING_DAYS_PER_3MONTHS`), 연 252일(`TRADING_DAYS_PER_YEAR`) — 달력 일수가 아닌 config 값 사용.
- **NaN 처리:** 모든 계산은 NaN에 안전해야 한다. 누락된 순위는 `worst_rank + 1`로 채움. 배당 없는 종목은 0.0 기본값.
- **로깅:** `logging` 모듈 사용 (형식: `%(asctime)s | %(levelname)s | %(message)s`). `print()` 사용 금지.
- **API 안정성:** 모든 외부 호출에 지수 백오프 재시도 로직 필요. yfinance는 초당 5회 호출 제한.
- **진행 상황 보고:** 장시간 작업 시 50개 단위로 로그 출력.
- **필터 조건:** 주식은 거래일 220일 이상 + 일평균 거래대금 $1억 이상. ETF는 거래일 220일(1년) + 1100일(5년) 이상 + 일평균 거래대금 $5천만 이상.
- **API 키 관리:** `ANTHROPIC_API_KEY`는 `.env` 파일에 저장하고 `.gitignore`로 추적 제외. 코드에 키를 하드코딩하지 말 것. Claude API 모델/토큰 설정은 `config.py`에서 관리(`CLAUDE_MODEL`, `CLAUDE_MAX_TOKENS`).
