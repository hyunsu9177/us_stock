"""
공통 유틸리티 함수들
"""
import re
import time
import logging
from typing import Optional, Tuple
from io import StringIO

import numpy as np
import pandas as pd
import requests

from config import (
    WIKI_TIMEOUT, WIKI_RETRIES, WIKI_BACKOFF, WIKI_USER_AGENT,
    R2_MIN, RSI_PERIOD
)

logger = logging.getLogger(__name__)


# =========================
# 기본 유틸리티
# =========================
def fix_symbol(symbol: str) -> str:
    """심볼에서 점(.)을 하이픈(-)으로 변경"""
    return symbol.replace('.', '-') if '.' in symbol else symbol


def safe_clip(x, lo: Optional[float] = None, hi: Optional[float] = None) -> float:
    """값을 안전하게 클리핑"""
    if x is None or pd.isna(x):
        return np.nan
    if lo is not None:
        x = max(x, lo)
    if hi is not None:
        x = min(x, hi)
    return x


def safe_pct(a, b) -> Optional[float]:
    """안전한 퍼센트 변화율 계산"""
    try:
        if b == 0 or b is None or a is None:
            return None
        return a / b - 1.0
    except Exception:
        return None


# =========================
# 기술적 지표
# =========================
def rsi_simple(series: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """
    단순 이동평균 방식 RSI
    (test_daily.py 원본 방식)
    """
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(period).mean()
    avg_loss = loss.rolling(period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def rsi_wilder(series: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """
    Wilder's 지수이동평균 방식 RSI
    (test_etf.py 원본 방식 - 더 정확함)
    """
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1/period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1/period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))
    return rsi.bfill().ffill()


# 기본값으로 Wilder 방식 사용 (더 정확함)
def rsi(series: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """RSI 계산 (기본값: Wilder's 방식)"""
    return rsi_wilder(series, period)


# =========================
# 최대 낙폭 (MDD)
# =========================
def calculate_mdd(close: pd.Series) -> float:
    """
    최대 낙폭(Maximum Drawdown) 계산

    Args:
        close: 종가 시리즈

    Returns:
        MDD 값 (음수, 예: -0.30 = -30%). 데이터 부족 시 NaN.
    """
    close = close.dropna()
    if len(close) < 2:
        return np.nan
    cummax = close.cummax()
    drawdown = (close - cummax) / cummax
    return float(drawdown.min())


# =========================
# 장기 추세 분석
# =========================
def uptrend_by_regression(
    close: pd.Series,
    r2_min: float = R2_MIN
) -> Tuple[bool, float, float]:
    """
    로그가격 ~ 시간 선형회귀 분석

    Returns:
        (is_uptrend, slope, r2)
        - is_uptrend: slope > 0 and R^2 >= r2_min
        - slope: 회귀선 기울기
        - r2: 결정계수 (R-squared)
    """
    y = np.log(close.dropna().values)
    n = len(y)
    if n < 60:
        return False, np.nan, np.nan

    x = np.arange(n, dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    y_hat = slope * x + intercept
    ss_res = np.sum((y - y_hat) ** 2)
    ss_tot = np.sum((y - np.mean(y)) ** 2)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    ok = (slope > 0) and (r2 >= r2_min)

    return ok, slope, r2


# =========================
# Wikipedia 스크래핑
# =========================
def read_wiki_table(url: str, attrs=None, table_index: int = 0, timeout: int = WIKI_TIMEOUT):
    """
    Wikipedia 테이블을 안정적으로 읽기

    1) 브라우저 User-Agent로 먼저 요청
    2) 실패 시 Wikipedia REST API로 폴백
    3) 각 단계에서 재시도(backoff) 적용

    Returns:
        DataFrame with ['Symbol', 'Company'] columns
    """
    session = requests.Session()
    session.headers.update({
        "User-Agent": WIKI_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://en.wikipedia.org/",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    })

    def fetch_html(u: str) -> str:
        """HTML 가져오기 (재시도 로직 포함)"""
        delay = 1.0
        last_exc = None
        for attempt in range(WIKI_RETRIES):
            try:
                resp = session.get(u, timeout=timeout)
                if resp.status_code == 200 and resp.text:
                    return resp.text
                last_exc = RuntimeError(f"HTTP {resp.status_code}")
            except requests.RequestException as e:
                last_exc = e
                logger.debug(f"Wikipedia 요청 실패 (시도 {attempt + 1}/{WIKI_RETRIES}): {e}")
            except Exception as e:
                last_exc = e

            time.sleep(delay)
            delay *= WIKI_BACKOFF

        if last_exc:
            raise last_exc
        raise RuntimeError("Unknown error while fetching HTML")

    def try_parse(html_text: str) -> pd.DataFrame:
        """HTML에서 테이블 파싱"""
        try:
            tables = pd.read_html(StringIO(html_text), attrs=attrs or None)
            if not tables:
                raise ValueError("No tables found in HTML")

            # 모든 테이블을 순회하며 적합한 것 찾기
            for df in tables:
                # Symbol/Ticker 컬럼 찾기
                sym_col = next(
                    (c for c in df.columns
                     if 'symbol' in str(c).lower() or 'ticker' in str(c).lower()),
                    None
                )
                # Company/Security/Name 컬럼 찾기
                name_col = next(
                    (c for c in df.columns
                     if 'company' in str(c).lower()
                     or 'security' in str(c).lower()
                     or 'name' in str(c).lower()),
                    None
                )

                if sym_col is not None:
                    out = df[[sym_col]].copy() if name_col is None else df[[sym_col, name_col]].copy()
                    out.columns = ['Symbol'] if name_col is None else ['Symbol', 'Company']
                    if 'Company' not in out.columns:
                        out['Company'] = ''
                    out = out.dropna(subset=['Symbol'])
                    out['Symbol'] = out['Symbol'].astype(str).str.strip()
                    out['Company'] = out['Company'].astype(str).str.strip()

                    if not out.empty:
                        return out

            raise ValueError("Could not find a table with 'Symbol' or 'Ticker' column")

        except Exception as e:
            raise e

    # 1) 원본 URL 시도
    try:
        html = fetch_html(url)
        return try_parse(html)
    except Exception as e:
        logger.debug(f"원본 URL 실패: {e}")

    # 2) Wikipedia REST API 폴백
    try:
        m = re.match(r"https?://en\.wikipedia\.org/wiki/(.+)", url)
        if m:
            title = m.group(1)
            rest_url = f"https://en.wikipedia.org/api/rest_v1/page/html/{title}"
            html = fetch_html(rest_url)
            return try_parse(html)
    except Exception as e:
        logger.debug(f"REST API 폴백 실패: {e}")

    # 3) 최종 실패
    raise RuntimeError(f"read_html 실패: {url} (원본/REST 모두 실패)")


# =========================
# 종목 리스트 로더
# =========================
def load_sp500() -> pd.DataFrame:
    """S&P 500 구성 종목 로드"""
    return read_wiki_table('https://en.wikipedia.org/wiki/List_of_S%26P_500_companies')


def load_nasdaq100() -> pd.DataFrame:
    """NASDAQ 100 구성 종목 로드"""
    return read_wiki_table('https://en.wikipedia.org/wiki/NASDAQ-100')


def load_sp400() -> pd.DataFrame:
    """S&P 400 구성 종목 로드"""
    return read_wiki_table('https://en.wikipedia.org/wiki/List_of_S%26P_400_companies')


# =========================
# 랭킹 및 스코어 계산
# =========================
def calculate_multi_score(
    df: pd.DataFrame,
    rank_definitions: dict,
    weights: dict,
    uptrend_bonus_col: Optional[str] = None,
    uptrend_bonus_value: float = 0
) -> pd.DataFrame:
    """
    멀티팩터 스코어 계산

    Args:
        df: 데이터프레임
        rank_definitions: {'rank_name': ('column_name', high_is_good), ...}
        weights: {'rank_name': weight_value, ...}
        uptrend_bonus_col: 우상향 보너스 적용 컬럼명 (선택)
        uptrend_bonus_value: 우상향 보너스 값 (선택)

    Returns:
        스코어가 추가된 데이터프레임
    """
    # 개별 랭크 계산
    for rname, (col, high_is_good) in rank_definitions.items():
        if col in df.columns:
            df[rname] = df[col].rank(ascending=not high_is_good, method='min')

    # 사용 가능한 랭크만 가중치 적용 + 동적 정규화
    rank_cols = [r for r in rank_definitions.keys() if r in df.columns]
    active_weights = {k: weights.get(k, 0.0) for k in rank_cols if k in weights}
    w_sum = sum(active_weights.values()) if active_weights else 1.0
    if w_sum == 0:
        w_sum = 1.0
    active_weights = {k: v / w_sum for k, v in active_weights.items()}

    # 스코어 계산
    df['multi_score'] = 0.0
    for k in rank_cols:
        if k in active_weights:
            # 결측 랭크는 '가장 나쁜 순위(max+1)'로 대체
            worst_rank = df[k].max(skipna=True)
            worst_rank = (worst_rank if pd.notna(worst_rank) else 0) + 1
            df['multi_score'] += df[k].fillna(worst_rank) * active_weights[k]

    # 우상향 보너스 적용 (감점 → 낮을수록 상위)
    if uptrend_bonus_col and uptrend_bonus_col in df.columns:
        df['multi_score'] = df['multi_score'] - df[uptrend_bonus_col] * uptrend_bonus_value

    return df


# =========================
# 결과 포매팅
# =========================
def format_percentage(x) -> str:
    """퍼센트 포매팅"""
    return "" if pd.isna(x) else f"{x*100:.2f}%"


def format_price(x) -> str:
    """가격 포매팅"""
    return "" if pd.isna(x) else f"{x:.2f}"


def format_large_number(x, divisor: int = 10000) -> str:
    """큰 숫자 포매팅 (만 단위 등)"""
    return "" if pd.isna(x) else f"{x/divisor:,.2f}"


def _fmt_pct(x):
    """비율 값을 퍼센트 문자열로 변환 (0.4214 → '42.14%')"""
    return "" if pd.isna(x) else f"{x * 100:.2f}%"


def _fmt_price(x):
    """가격 값을 소수점 2자리 문자열로 변환"""
    return "" if pd.isna(x) else f"{x:.2f}"


def _fmt_round2(x):
    """숫자를 소수점 2자리로 반올림한 문자열로 변환"""
    return "" if pd.isna(x) else f"{float(x):.2f}"


def _fmt_int(x):
    """숫자를 정수 문자열로 변환"""
    return "" if pd.isna(x) else f"{int(x)}"


def format_output_dataframe(
    df: pd.DataFrame,
    percent_cols: list,
    price_cols: list,
    large_num_cols: dict = None
) -> pd.DataFrame:
    """
    출력용 데이터프레임 포매팅

    Args:
        df: 원본 데이터프레임
        percent_cols: 퍼센트로 표시할 컬럼 리스트
        price_cols: 가격으로 표시할 컬럼 리스트
        large_num_cols: {원본컬럼: (새컬럼명, divisor)} 딕셔너리
    """
    display = df.copy()

    # 퍼센트 컬럼 변환 (비율 → "42.14%" 문자열)
    for col in percent_cols:
        if col in display.columns:
            display[col] = display[col].apply(_fmt_pct)

    # 가격 컬럼 포매팅
    for col in price_cols:
        if col in display.columns:
            display[col] = display[col].apply(_fmt_price)

    # 큰 숫자 변환
    if large_num_cols:
        for orig_col, (new_col, divisor) in large_num_cols.items():
            if orig_col in display.columns:
                display[new_col] = display[orig_col].apply(
                    lambda x, d=divisor: "" if pd.isna(x) else f"{x / d:,.2f}"
                )

    # 기타 숫자 컬럼 소수점 2자리 반올림
    for col in ['PER', 'PBR', 'RSI14', 'RSI거리', 'multi_score',
                '부채비율', '베타', '20일변동성(%)', '20일변동성',
                '운용보수(%)']:
        if col in display.columns:
            display[col] = display[col].apply(_fmt_round2)

    # 정수 컬럼
    for col in ['5년우상향']:
        if col in display.columns:
            display[col] = display[col].apply(_fmt_int)

    return display
