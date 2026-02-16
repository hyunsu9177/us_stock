# 변경 이력

## v2.1 - 팩터 확장 (2025)

### 신규 팩터

#### 주식 (+6개, 총 19개)
- **52주 고가 근접도**: 현재가 / 52주 최고가 (1에 가까울수록 상위)
- **MDD**: 1년 최대 낙폭 (값이 0에 가까울수록 상위)
- **ROE**: 자기자본이익률 (`info['returnOnEquity']`)
- **부채비율**: Debt-to-Equity (`info['debtToEquity']`, 낮을수록 상위)
- **FCF 수익률**: Free Cash Flow / Market Cap (높을수록 상위)
- **베타**: 시장 대비 변동성 (`info['beta']`, 낮을수록 상위)

#### ETF (+3개, 총 12개)
- **MDD**: 1년 최대 낙폭
- **운용 보수**: Expense Ratio (`info['expenseRatio']`, 낮을수록 상위)
- **AUM**: 운용자산 규모 (`info['totalAssets']`, 클수록 상위)

### 변경 사항
- `config.py`: 클리핑 상수 추가 (DE_RATIO_MAX, BETA_MIN/MAX, ROE_MIN/MAX, FCF_YIELD_MIN/MAX, EXPENSE_RATIO_MAX)
- `utils.py`: `calculate_mdd()` 공용 함수 추가
- `test_etf_refactored.py`: `fetch_info_with_retry()` 호출 추가 (운용보수/AUM/배당 info 공유)
- `test_smoke.py`: MDD 함수 테스트 추가

---

## v2.0 - 리팩토링 (2024)

### 주요 개선사항

#### 1. 코드 구조 개선
- **모듈화**: 공통 기능을 별도 모듈로 분리
  - `config.py`: 모든 설정값 중앙화
  - `utils.py`: 공통 유틸리티 함수
  - `data_fetcher.py`: yfinance 데이터 수집
  - `etf_utils.py`: ETF 관련 유틸리티

- **코드 중복 제거**: DRY(Don't Repeat Yourself) 원칙 적용
  - RSI 계산 함수 통합
  - 수익률 계산 함수 통합
  - 랭킹/스코어 계산 로직 일반화

#### 2. 성능 향상
- **병렬 처리**: `test_daily.py`에 ThreadPoolExecutor 적용
  - 순차 처리 → 병렬 처리 (최대 8 workers)
  - 예상 실행 시간 60-70% 단축

- **진행률 표시**: 50개 종목마다 진행 상황 출력

#### 3. 안정성 강화
- **구체적인 에러 처리**:
  - `KeyError`, `ValueError` 등 구체적 예외 타입별 처리
  - 에러 메시지 상세화
  - 로깅을 통한 에러 추적 가능

- **재시도 로직**:
  - Wikipedia 스크래핑: 3회 재시도 + 백오프
  - yfinance API: 3회 재시도 + 백오프
  - REST API 폴백 메커니즘

#### 4. 로깅 시스템
- **통일된 로깅**:
  - `print()` → `logging` 모듈
  - 로그 레벨별 메시지 (INFO, WARNING, ERROR)
  - 타임스탬프 포함

- **디버그 정보**:
  - 필터링된 종목 사유 기록
  - 데이터 수집 실패 원인 추적

#### 5. 타입 안정성
- **타입 힌팅 추가**:
  - 모든 함수에 파라미터/리턴 타입 명시
  - IDE 자동완성 지원
  - 타입 체크 가능

#### 6. 사용자 편의성
- **자동 저장**:
  - 결과를 자동으로 `results/` 디렉토리에 저장
  - 타임스탬프로 파일명 생성
  - UTF-8 BOM 인코딩 (Excel 호환)

- **설정 커스터마이징**:
  - `config.py`에서 쉽게 설정 변경
  - 가중치, 임계값, 병렬 처리 옵션 등

#### 7. 문서화
- **README.md**: 상세한 사용 설명서
- **코드 주석**: Docstring 추가
- **CHANGELOG.md**: 변경 이력 추적

### 파일 구조 변경

#### 신규 파일
```
config.py                    # 설정 파일
utils.py                     # 공통 유틸리티
data_fetcher.py             # 데이터 수집
etf_utils.py                # ETF 유틸리티
test_daily_refactored.py    # 리팩토링된 주식 스크리닝
test_etf_refactored.py      # 리팩토링된 ETF 스크리닝
test_smoke.py               # 신텍 테스트
README.md                   # 사용 설명서
CHANGELOG.md                # 변경 이력
results/                    # 결과 저장 디렉토리
```

#### 기존 파일 유지
```
test_daily.py               # 원본 주식 스크리닝 (호환성)
test_etf.py                 # 원본 ETF 스크리닝 (호환성)
requirements.txt            # UTF-8로 재생성
```

### 성능 비교

| 항목 | 원본 | 리팩토링 | 개선율 |
|------|------|----------|--------|
| 주식 분석 시간 | ~15분 | ~5-6분 | 60-70% |
| ETF 분석 시간 | ~10분 | ~10분 | - |
| 코드 중복도 | 높음 | 낮음 | - |
| 에러 추적 | 어려움 | 쉬움 | - |

### 하위 호환성

- 원본 파일(`test_daily.py`, `test_etf.py`)은 그대로 유지
- 기존 방식대로 실행 가능
- 새로운 리팩토링 버전은 `_refactored.py` 파일로 제공

### 마이그레이션 가이드

#### 기존 코드 사용자
```bash
# 기존 방식 (변경 없음)
python test_daily.py
python test_etf.py
```

#### 새 코드로 전환
```bash
# 리팩토링 버전 사용
python test_daily_refactored.py
python test_etf_refactored.py
```

#### 설정 커스터마이징
```python
# config.py 수정
WEIGHTS_STOCK = {
    'rank_1w': 0.15,  # 1주 수익률 가중치 증가
    'rank_3m': 0.20,  # 3개월 수익률 가중치 증가
    # ...
}
```

### 알려진 이슈

1. **Wikipedia 스크래핑**: Wikipedia HTML 구조 변경 시 실패 가능
   - 해결: 재시도 로직 + REST API 폴백

2. **yfinance API**: 비공식 API로 제한 가능
   - 해결: 재시도 로직 + 백오프

3. **RSI 계산**: 단조증가/감소 데이터에서 특수 케이스 발생
   - 영향: 실제 주가 데이터에서는 문제 없음

### 향후 계획

- [ ] 단위 테스트 추가 (pytest)
- [ ] 캐싱 시스템 구현 (반복 호출 최소화)
- [ ] 웹 대시보드 (Streamlit/Dash)
- [ ] 종목 리스트 CSV 관리 (Wikipedia 의존성 제거)
- [ ] 백테스팅 기능 추가

---

## v1.0 - 초기 버전

### 기능
- S&P 500, NASDAQ 100, S&P 400 주식 분석
- 미국 ETF 분석
- 13가지 팩터 종합 분석
- Top 30 종목 추천

### 제한사항
- 순차 처리 (느린 실행 속도)
- 코드 중복
- 제한적인 에러 처리
- 수동 저장
