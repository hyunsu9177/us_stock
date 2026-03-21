"""
데이터 수집 관련 함수들 (yfinance)
"""
import random
import time
import logging
import threading
from typing import Optional

import pandas as pd
import yfinance as yf

from config import (
    YF_RETRIES, YF_BACKOFF, YF_RATE_LIMIT,
    YF_INITIAL_DELAY_HISTORY, YF_INITIAL_DELAY_INFO
)

logger = logging.getLogger(__name__)


class RateLimiter:
    """Thread-safe rate limiter: 초당 호출 수 제한"""

    def __init__(self, calls_per_second: float):
        self._min_interval = 1.0 / calls_per_second
        self._lock = threading.Lock()
        self._last_time = 0.0

    def acquire(self):
        with self._lock:
            now = time.monotonic()
            wait_time = self._min_interval - (now - self._last_time)
            if wait_time > 0:
                # lock 해제 후 sleep하여 다른 스레드 블로킹 최소화
                self._last_time = now + wait_time
            else:
                self._last_time = now
                wait_time = 0
        if wait_time > 0:
            time.sleep(wait_time)


_yf_limiter = RateLimiter(YF_RATE_LIMIT)


def fetch_history_with_retry(
    symbol: str,
    period: str,
    auto_adjust: bool = False,
    actions: bool = False
) -> pd.DataFrame:
    """
    재시도 로직이 포함된 yfinance history 조회

    Args:
        symbol: 종목 심볼
        period: 기간 (예: '1y', '5y', 'max')
        auto_adjust: 자동 조정 여부
        actions: 배당/분할 정보 포함 여부

    Returns:
        가격 데이터 DataFrame

    Raises:
        Exception: 최대 재시도 후에도 실패 시
    """
    delay = YF_INITIAL_DELAY_HISTORY
    last_exc = None

    for attempt in range(YF_RETRIES):
        try:
            _yf_limiter.acquire()
            return yf.Ticker(symbol).history(
                period=period,
                auto_adjust=auto_adjust,
                actions=actions
            )
        except Exception as e:
            last_exc = e
            logger.warning(
                f"yfinance history 실패 ({symbol}, {period}) "
                f"- 시도 {attempt + 1}/{YF_RETRIES}: {e}"
            )
            jitter = random.uniform(0, 0.5)
            time.sleep(delay + jitter)
            delay *= YF_BACKOFF

    logger.error(f"yfinance history 최종 실패: {symbol}, {period}")
    raise last_exc


def fetch_info_with_retry(symbol: str) -> dict:
    """
    재시도 로직이 포함된 yfinance info 조회

    Args:
        symbol: 종목 심볼

    Returns:
        종목 정보 딕셔너리 (실패 시 빈 딕셔너리)
    """
    delay = YF_INITIAL_DELAY_INFO
    last_exc = None

    for attempt in range(YF_RETRIES):
        try:
            _yf_limiter.acquire()
            t = yf.Ticker(symbol)
            # yfinance 버전에 따라 get_info() 또는 info 사용
            return t.get_info() if hasattr(t, "get_info") else t.info
        except Exception as e:
            last_exc = e
            logger.warning(
                f"yfinance info 실패 ({symbol}) "
                f"- 시도 {attempt + 1}/{YF_RETRIES}: {e}"
            )
            jitter = random.uniform(0, 0.5)
            time.sleep(delay + jitter)
            delay *= YF_BACKOFF

    logger.warning(f"yfinance info 조회 실패: {symbol} - {last_exc}")
    return {}


def extract_dividend_yield_ttm(
    symbol: str,
    hist_1y: pd.DataFrame,
    info: Optional[dict] = None,
    ticker: Optional[object] = None
) -> Optional[float]:
    """
    TTM(Trailing Twelve Months) 배당수익률 계산

    1순위: 실제 배당금 합계 / 현재가
    2순위: info의 dividendYield 계열 필드

    Args:
        symbol: 종목 심볼
        hist_1y: 1년 가격 데이터
        info: 미리 조회한 종목 정보 딕셔너리 (없으면 내부에서 조회)
        ticker: 미리 생성한 yf.Ticker 객체 (없으면 내부에서 생성)

    Returns:
        배당수익률 (없으면 None)
    """
    # 1) TTM 배당금 직접 계산
    try:
        if ticker is None:
            _yf_limiter.acquire()
        t = ticker if ticker is not None else yf.Ticker(symbol)
        div = t.dividends
        if div is not None and not div.empty:
            end_date = hist_1y.index[-1]
            start_date = end_date - pd.DateOffset(years=1)
            # timezone 정규화
            if hasattr(div.index, 'tz') and div.index.tz is not None:
                if hasattr(start_date, 'tz') and start_date.tz is None:
                    start_date = start_date.tz_localize(div.index.tz)
            div_ttm = float(div[div.index >= start_date].sum())
            last_close = float(hist_1y["Close"].iloc[-1])
            if last_close > 0:
                return div_ttm / last_close
    except Exception as e:
        logger.debug(f"TTM 배당 계산 실패 ({symbol}): {e}")

    # 2) info의 배당수익률 필드 사용
    if info is None:
        info = fetch_info_with_retry(symbol)
    if isinstance(info, dict):
        # 주식: dividendYield 우선, ETF: yield 우선
        for key in ["dividendYield", "yield", "trailingAnnualDividendYield",
                     "fiveYearAvgDividendYield"]:
            value = info.get(key)
            if value is not None:
                try:
                    return float(value)
                except (ValueError, TypeError):
                    continue

    return None


def get_spy_baseline() -> tuple:
    """
    SPY 기준 수익률 계산 (참고용)

    Returns:
        (spy_1w, spy_1m): 1주/1개월 수익률
    """
    try:
        _yf_limiter.acquire()
        spy = yf.Ticker("SPY")
        close = spy.history(period="1y", auto_adjust=False)['Close'].dropna()

        if close.empty or len(close) < 23:
            raise RuntimeError("SPY 1년 데이터 부족")

        spy_1w = None
        spy_1m = None

        if len(close) > 6:
            spy_1w = (close.iloc[-1] / close.iloc[-6]) - 1
        if len(close) > 22:
            spy_1m = (close.iloc[-1] / close.iloc[-22]) - 1

        return spy_1w, spy_1m

    except Exception as e:
        logger.warning(f"SPY 기준 데이터 조회 실패: {e}")
        return None, None
