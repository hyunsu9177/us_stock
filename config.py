"""
설정 파일: 모든 상수와 가중치 정의
"""

# =========================
# 거래일수 기준
# =========================
TRADING_DAYS_PER_WEEK = 5
TRADING_DAYS_PER_3MONTHS = 63
TRADING_DAYS_PER_YEAR = 252
MIN_TRADING_DAYS_1Y = 220
MIN_TRADING_DAYS_5Y = 1100

# =========================
# 유동성 필터
# =========================
MIN_DOLLAR_VOL_20_STOCK = 100_000_000  # 주식: 1억 달러
MIN_DOLLAR_VOL_20_ETF = 50_000_000     # ETF: 5천만 달러

# =========================
# 장기 추세 분석
# =========================
UPTREND_5Y_THRESHOLD = 0.30  # 5년 +30% 이상
UPTREND_5Y_BONUS_STOCK = 8   # 주식 우상향 보너스
UPTREND_5Y_BONUS_ETF = 3     # ETF 우상향 보너스
R2_MIN = 0.15                # 회귀 적합도 최소값

# =========================
# 밸류에이션 클리핑
# =========================
PER_MIN = 0
PER_MAX = 100
PBR_MIN = 0
PBR_MAX = 20
DIV_YIELD_MIN = 0
DIV_YIELD_MAX = 0.2
DE_RATIO_MAX = 500       # 부채비율 상한 (%)
BETA_MIN = -1
BETA_MAX = 3
ROE_MIN = -1.0
ROE_MAX = 2.0
FCF_YIELD_MIN = -0.5
FCF_YIELD_MAX = 1.0
EXPENSE_RATIO_MAX = 0.03  # ETF 운용 보수 상한

# =========================
# 기술적 지표
# =========================
RSI_PERIOD = 14
RSI_TARGET = 60  # RSI 중립 기준
VOLATILITY_PERIOD = 20
VOLUME_CHANGE_PERIOD = 20

# =========================
# 결과 출력
# =========================
TOP_N = 30

# =========================
# 멀티팩터 가중치 - 주식
# =========================
WEIGHTS_STOCK = {
    # 모멘텀
    'rank_1w': 0.10,      # 1주 수익률
    'rank_3m': 0.18,      # 3개월 수익률
    'rank_1y': 0.14,      # 1년 수익률

    # 리스크/기술적
    'rank_vol': 0.07,     # 20일 변동성(낮을수록 좋음)
    'rank_rsi': 0.07,     # RSI 거리(낮을수록 좋음)
    'rank_volchg': 0.05,  # 거래량 변화율

    # 밸류에이션/인컴
    'rank_per': 0.07,     # PER (낮을수록 좋음)
    'rank_pbr': 0.07,     # PBR (낮을수록 좋음)
    'rank_div': 0.05,     # 배당수익률

    # 펀더멘털
    'rank_eps': 0.10,     # EPS 성장률
    'rank_rev': 0.15,     # 매출 성장률
    'rank_profit': 0.10,  # 순이익률

    # 장기 추세
    'rank_longret5y': 0.05,  # 5년 수익률

    # 리스크/펀더멘털 확장
    'rank_52whigh': 0.06,    # 52주 고가 근접도
    'rank_mdd': 0.05,        # 최대 낙폭 (MDD)
    'rank_beta': 0.04,       # 베타
    'rank_roe': 0.06,        # ROE
    'rank_de': 0.05,         # 부채비율
    'rank_fcfy': 0.05,       # FCF 수익률
}

# =========================
# 멀티팩터 가중치 - ETF
# =========================
WEIGHTS_ETF = {
    "rank_1w": 0.10,          # 1주 수익률
    "rank_3m": 0.18,          # 3개월 수익률
    "rank_1y": 0.14,          # 1년 수익률
    "rank_vol": 0.07,         # 20일 변동성(낮을수록 우수)
    "rank_rsi": 0.07,         # RSI 거리(낮을수록 우수)
    "rank_volchg": 0.10,      # 거래량 변화율
    "rank_liquidity": 0.10,   # 20일 평균 거래대금
    "rank_longret5y": 0.20,   # 5년 수익률
    "rank_div": 0.05,         # 배당수익률

    # 비용/규모 확장
    "rank_expense": 0.06,     # 운용 보수
    "rank_mdd": 0.05,         # 최대 낙폭 (MDD)
    "rank_aum": 0.04,         # 운용자산 (AUM)
}

# =========================
# Wikipedia 설정
# =========================
WIKI_TIMEOUT = 15
WIKI_RETRIES = 3
WIKI_BACKOFF = 1.8
WIKI_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)

# =========================
# yfinance 설정
# =========================
YF_RETRIES = 3
YF_BACKOFF = 2.0
YF_TIMEOUT = 10
YF_RATE_LIMIT = 5  # 초당 최대 API 호출 수 (rate limit 방지)
YF_INITIAL_DELAY_HISTORY = 2.0  # fetch_history_with_retry 초기 대기시간
YF_INITIAL_DELAY_INFO = 1.0     # fetch_info_with_retry 초기 대기시간

# =========================
# 멀티스레딩 설정
# =========================
MAX_WORKERS = 8  # 배치 다운로드로 rate limit 부담 감소, 병렬성 증가

# =========================
# ETF 거래소 목록
# =========================
ETF_EXCHANGES = ["NYSE", "NASDAQ", "ARCA", "BATS", "AMEX"]
EXCLUDE_LEV_INV = True  # 레버리지/인버스 ETF 제외

# =========================
# 결과 저장 설정
# =========================
RESULTS_DIR = "results"
AUTO_SAVE_RESULTS = True

# =========================
# Claude API 설정
# =========================
CLAUDE_MODEL = "claude-haiku-4-5-20251001"   # 빠르고 저렴한 모델
CLAUDE_MAX_TOKENS = 300
