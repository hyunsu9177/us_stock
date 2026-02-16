"""
신텍 테스트: 기본 기능 동작 확인
"""
import logging
from utils import rsi, uptrend_by_regression, fix_symbol, calculate_mdd
from data_fetcher import fetch_history_with_retry
import pandas as pd
import numpy as np

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def test_utils():
    """유틸리티 함수 테스트"""
    logger.info("=== 유틸리티 함수 테스트 ===")

    # fix_symbol 테스트
    assert fix_symbol("BRK.B") == "BRK-B"
    assert fix_symbol("AAPL") == "AAPL"
    logger.info("✓ fix_symbol 테스트 통과")

    # RSI 테스트 (충분한 데이터 제공)
    # 상승 추세 데이터 생성
    sample_data = pd.Series(range(100, 150))  # 50개 데이터포인트
    rsi_result = rsi(sample_data)
    assert len(rsi_result) == len(sample_data)
    # NA가 아닌 값이 있는지 확인
    valid_values = rsi_result.dropna()
    if len(valid_values) > 0:
        last_valid = valid_values.iloc[-1]
        assert 0 <= last_valid <= 100
        logger.info(f"✓ RSI 테스트 통과 (마지막 값: {last_valid:.2f})")
    else:
        logger.warning("⚠ RSI 테스트: 유효한 값이 없음 (데이터 부족)")

    # uptrend_by_regression 테스트
    uptrend_data = pd.Series(np.linspace(100, 200, 100))  # 우상향 데이터
    ok, slope, r2 = uptrend_by_regression(uptrend_data)
    assert ok == True
    assert slope > 0
    assert r2 > 0.9
    logger.info(f"✓ uptrend_by_regression 테스트 통과 (slope: {slope:.6f}, R²: {r2:.4f})")

def test_mdd():
    """MDD 함수 테스트"""
    logger.info("\n=== MDD 함수 테스트 ===")

    # 하락→회복 시나리오: 100→70→90 → MDD = -30%
    prices = pd.Series([100, 90, 80, 70, 75, 80, 85, 90])
    mdd = calculate_mdd(prices)
    assert abs(mdd - (-0.30)) < 1e-9, f"MDD 기대값 -0.30, 실제값 {mdd}"
    logger.info(f"✓ MDD 하락→회복 테스트 통과 (MDD: {mdd:.4f})")

    # 단조 상승: MDD = 0
    rising = pd.Series([100, 110, 120, 130, 140])
    mdd_rise = calculate_mdd(rising)
    assert mdd_rise == 0.0, f"단조 상승 MDD 기대값 0.0, 실제값 {mdd_rise}"
    logger.info(f"✓ MDD 단조상승 테스트 통과 (MDD: {mdd_rise:.4f})")

    # 빈 시리즈
    empty = pd.Series([], dtype=float)
    mdd_empty = calculate_mdd(empty)
    assert pd.isna(mdd_empty), f"빈 시리즈 MDD 기대값 NaN, 실제값 {mdd_empty}"
    logger.info("✓ MDD 빈 시리즈 테스트 통과 (NaN)")


def test_data_fetcher():
    """데이터 수집 함수 테스트"""
    logger.info("\n=== 데이터 수집 함수 테스트 ===")

    # AAPL 1개월 데이터 수집
    try:
        hist = fetch_history_with_retry("AAPL", "1mo")
        assert not hist.empty
        assert "Close" in hist.columns
        logger.info(f"✓ 데이터 수집 테스트 통과 (AAPL, {len(hist)}일)")
    except Exception as e:
        logger.error(f"✗ 데이터 수집 실패: {e}")
        raise

def main():
    logger.info("신텍 테스트 시작\n")

    try:
        test_utils()
        test_mdd()
        test_data_fetcher()
        logger.info("\n" + "="*50)
        logger.info("모든 테스트 통과! ✓")
        logger.info("="*50)
    except Exception as e:
        logger.error(f"\n테스트 실패: {e}")
        raise

if __name__ == "__main__":
    main()
