"""
ETF 멀티팩터 스크리닝
(NYSE, NASDAQ, ARCA, BATS, AMEX)

리팩토링 버전:
- 공통 모듈 사용
- 로깅 적용
- 에러 처리 개선
- 결과 자동 저장
"""
import logging
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import numpy as np

from config import (
    MIN_TRADING_DAYS_1Y, MIN_TRADING_DAYS_5Y,
    MIN_DOLLAR_VOL_20_ETF, UPTREND_5Y_THRESHOLD, UPTREND_5Y_BONUS_ETF,
    TRADING_DAYS_PER_WEEK, TRADING_DAYS_PER_3MONTHS,
    EXPENSE_RATIO_MAX,
    TOP_N, WEIGHTS_ETF, MAX_WORKERS, RESULTS_DIR, AUTO_SAVE_RESULTS,
    EXCLUDE_LEV_INV
)
from utils import rsi, calculate_multi_score, calculate_mdd, safe_pct, safe_clip
from data_fetcher import (
    fetch_history_with_retry, fetch_info_with_retry, extract_dividend_yield_ttm
)
from etf_utils import get_etf_list_by_plain_text, is_leveraged_or_inverse
from ai_comment import generate_market_summary

# =========================
# 로깅 설정
# =========================
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)
logging.getLogger("yfinance").setLevel(logging.ERROR)


# =========================
# ETF 테마 분류
# =========================
def classify_etf_theme(name: str) -> str:
    """ETF명 키워드 매칭으로 테마 분류"""
    upper = (name or '').upper()
    if any(k in upper for k in ('EAFE', 'INTERNATIONAL', 'EUROPE', 'JAPAN', 'CANADA')):
        return '해외선진국'
    if any(k in upper for k in ('EMERGING', 'LATIN', 'MEXICO', 'KOREA')):
        return '신흥국'
    if any(k in upper for k in ('GOLD', 'SILVER', 'PLATINUM', 'PRECIOUS')):
        return '금은'
    if any(k in upper for k in ('ENERGY', 'OIL')):
        return '에너지'
    if 'VALUE' in upper:
        return '밸류'
    if any(k in upper for k in ('BOND', 'TREASURY', 'FIXED INCOME')):
        return '채권'
    if any(k in upper for k in ('REAL ESTATE', 'REIT')):
        return '부동산'
    return '기타'


# =========================
# 개별 ETF 분석 함수
# =========================
def analyze_etf(symbol: str) -> dict:
    """
    개별 ETF 분석

    Args:
        symbol: ETF 심볼

    Returns:
        분석 결과 딕셔너리 (실패 시 None)
    """
    try:
        # 1) 데이터 수집
        h1y = fetch_history_with_retry(symbol, "1y")
        h5y = fetch_history_with_retry(symbol, "5y")

        # 1년 데이터가 없는 경우: 가용기간(max) 데이터로 최고/최저/현재가만 반환
        if h1y.empty:
            try:
                h_any = fetch_history_with_retry(symbol, "max")
                if h_any is not None and not h_any.empty:
                    c_any = h_any["Close"].dropna()
                    if not c_any.empty:
                        return {
                            "티커": symbol,
                            "현재가(가용기간)": float(c_any.iloc[-1]),
                            "최고가(가용기간)": float(c_any.max()),
                            "최저가(가용기간)": float(c_any.min()),
                            "스코어대상": False
                        }
            except Exception as e:
                logger.debug(f"{symbol}: 가용기간 데이터 조회 실패 - {e}")
            return None

        # 5년 데이터가 없으면 제외
        if h5y.empty:
            logger.debug(f"{symbol}: 5년 데이터 없음")
            return None

        # 최소 거래일수 조건
        if h1y.shape[0] < MIN_TRADING_DAYS_1Y or h5y.shape[0] < MIN_TRADING_DAYS_5Y:
            logger.debug(f"{symbol}: 거래일수 부족 (1y:{h1y.shape[0]}, 5y:{h5y.shape[0]})")
            return None

        # 기본 검증
        if h1y["Close"].max() == 0 or h1y["Volume"].fillna(0).max() == 0:
            logger.debug(f"{symbol}: 가격/거래량 데이터 이상")
            return None

        # 2) 가격/거래량 데이터
        c1y = h1y["Close"].dropna()
        v1y = h1y["Volume"].fillna(0)

        # 3) 수익률 계산
        ret_1w = safe_pct(c1y.iloc[-1], c1y.iloc[-TRADING_DAYS_PER_WEEK]) \
            if len(c1y) > TRADING_DAYS_PER_WEEK else None
        ret_3m = safe_pct(c1y.iloc[-1], c1y.iloc[-TRADING_DAYS_PER_3MONTHS]) \
            if len(c1y) > TRADING_DAYS_PER_3MONTHS else None
        ret_1y = safe_pct(c1y.iloc[-1], c1y.iloc[0]) if len(c1y) > 1 else None

        if ret_1w is None or ret_3m is None or ret_1y is None:
            logger.debug(f"{symbol}: 수익률 계산 불가")
            return None

        # 4) 변동성
        vol_20d = c1y.pct_change().rolling(20).std().iloc[-1] if len(c1y) >= 21 else None

        # 5) RSI
        rsi14 = rsi(c1y, 14).iloc[-1] if len(c1y) >= 15 else None
        rsi_dist = abs(float(rsi14) - 60.0) if rsi14 is not None and not pd.isna(rsi14) else None

        # 6) 유동성 필터
        if len(c1y) >= 20 and len(v1y) >= 20:
            dollar_vol_20 = float((c1y[-20:] * v1y[-20:]).mean())
            if pd.isna(dollar_vol_20) or dollar_vol_20 < MIN_DOLLAR_VOL_20_ETF:
                logger.debug(f"{symbol}: 거래대금 부족 (${dollar_vol_20:,.0f})")
                return None
        else:
            logger.debug(f"{symbol}: 유동성 계산 데이터 부족")
            return None

        # 7) 거래량 변화율
        avg_vol20 = v1y.iloc[-21:-1].mean() if len(v1y) > 21 else np.nan
        vol_change20 = (v1y.iloc[-1] / avg_vol20 - 1) \
            if pd.notna(avg_vol20) and avg_vol20 > 0 else np.nan

        # 8) 5년 수익률
        c5y = h5y["Close"].dropna()
        long_ret_5y = safe_pct(c5y.iloc[-1], c5y.iloc[0]) if not c5y.empty else None
        if long_ret_5y is None:
            logger.debug(f"{symbol}: 5년 수익률 계산 불가")
            return None

        is_uptrend_5y = int(long_ret_5y > UPTREND_5Y_THRESHOLD)

        # 9) MDD (1년 기준)
        mdd_1y = calculate_mdd(c1y)

        # 10) info 데이터 (운용보수, AUM, 배당수익률)
        info = fetch_info_with_retry(symbol)
        raw_er = info.get('netExpenseRatio') or info.get('expenseRatio')
        # yfinance는 퍼센트 값 반환 (0.0945 = 0.0945%), 분수로 변환 필요
        expense_ratio = safe_clip(
            raw_er / 100 if raw_er is not None else None,
            hi=EXPENSE_RATIO_MAX
        )
        aum = info.get('totalAssets')
        if aum is not None:
            try:
                aum = float(aum)
            except (ValueError, TypeError):
                aum = np.nan
        else:
            aum = np.nan

        # 11) 배당수익률 (info를 전달하여 중복 호출 방지)
        div_yield = extract_dividend_yield_ttm(symbol, h1y, info=info)

        # 12) 가격 정보
        last_price = float(c1y.iloc[-1]) if len(c1y) else None
        high_52w = float(c1y.max()) if len(c1y) else None
        low_52w = float(c1y.min()) if len(c1y) else None

        return {
            "티커": symbol,
            "현재가": last_price,
            "52주최고가": high_52w,
            "52주최저가": low_52w,
            "1주수익률": ret_1w,
            "3개월수익률": ret_3m,
            "1년수익률": ret_1y,
            "20일변동성": vol_20d,
            "RSI14": float(rsi14) if rsi14 is not None else None,
            "RSI거리": rsi_dist,
            "20일평균거래대금": dollar_vol_20,
            "거래량변화율(20일)": float(vol_change20) if pd.notna(vol_change20) else None,
            "5년수익률": long_ret_5y,
            "5년우상향": is_uptrend_5y,
            "MDD": mdd_1y,
            "운용보수": expense_ratio,
            "AUM": aum,
            "배당수익률": div_yield,
            "스코어대상": True
        }

    except KeyError as e:
        logger.warning(f"{symbol}: 데이터 키 오류 - {e}")
        return None
    except ValueError as e:
        logger.warning(f"{symbol}: 값 오류 - {e}")
        return None
    except Exception as e:
        logger.error(f"{symbol}: 예상치 못한 오류 - {e}", exc_info=False)
        return None


# =========================
# 메인 실행
# =========================
def main():
    logger.info("=== ETF 멀티팩터 스크리닝 시작 ===")

    # 1) ETF 목록 수집
    logger.info("ETF 목록 수집 중...")
    try:
        etf_list, etf_name_map = get_etf_list_by_plain_text()
    except Exception as e:
        logger.error(f"ETF 목록 수집 실패: {e}")
        return

    total_cnt = len(etf_list)
    logger.info(f"ETF 티커 취합 합계: {total_cnt}개")

    # 2) 레버리지/인버스 ETF 제외
    if EXCLUDE_LEV_INV:
        pre_cnt = total_cnt
        etf_list = [
            t for t in etf_list
            if not is_leveraged_or_inverse(t, etf_name_map.get(t, ""))
        ]
        logger.info(
            f"레버리지/인버스 제외 후: {len(etf_list)}개 "
            f"(제외 {pre_cnt - len(etf_list)}개)"
        )

    # 3) 병렬 데이터 수집
    logger.info(f"데이터 수집 중 (병렬 처리, {MAX_WORKERS} workers)...")
    results = []
    completed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(analyze_etf, sym): sym for sym in etf_list}

        for future in as_completed(futures):
            symbol = futures[future]
            completed += 1

            if completed % 50 == 0:
                logger.info(f"진행률: {completed}/{len(etf_list)} ({completed/len(etf_list)*100:.1f}%)")

            try:
                result = future.result()
                if result:
                    etf_name = etf_name_map.get(symbol, "")
                    result["ETF명"] = etf_name
                    result["테마"] = classify_etf_theme(etf_name)
                    results.append(result)
            except Exception as e:
                logger.error(f"{symbol}: Future 실행 오류 - {e}")

    logger.info(f"데이터 수집 완료: 총 {len(results)}개 ETF")

    if not results:
        logger.error("수집된 데이터가 없습니다.")
        return

    # 4) 데이터프레임 생성
    df = pd.DataFrame(results)

    # 스코어 대상이 아닌 행 분리 (1년 데이터 없는 경우)
    only_highlow_df = pd.DataFrame()
    if "스코어대상" in df.columns:
        only_highlow_df = df[df["스코어대상"] == False].copy()
        df = df[df["스코어대상"] != False].copy()

    if df.empty:
        logger.error("스코어 계산 가능한 ETF가 없습니다.")
        return

    # 배당수익률 결측치 0 처리
    if "배당수익률" in df.columns:
        df["배당수익률"] = df["배당수익률"].fillna(0.0)

    # 5) 랭크 정의
    rank_defs = {
        "rank_1w": ("1주수익률", True),
        "rank_3m": ("3개월수익률", True),
        "rank_1y": ("1년수익률", True),
        "rank_volchg": ("거래량변화율(20일)", True),
        "rank_longret5y": ("5년수익률", True),
        "rank_div": ("배당수익률", True),
        "rank_vol": ("20일변동성", False),
        "rank_rsi": ("RSI거리", False),
        "rank_liquidity": ("20일평균거래대금", True),
        "rank_expense": ("운용보수", False),
        "rank_mdd": ("MDD", True),
        "rank_aum": ("AUM", True),
    }

    # 6) 멀티팩터 스코어 계산
    logger.info("멀티팩터 스코어 계산 중...")
    df = calculate_multi_score(
        df,
        rank_defs,
        WEIGHTS_ETF,
        uptrend_bonus_col="5년우상향",
        uptrend_bonus_value=UPTREND_5Y_BONUS_ETF
    )

    # 7) Top N 추출
    topN = df.sort_values("multi_score", ascending=True).head(TOP_N).reset_index(drop=True)
    topN.insert(0, "rank", range(1, len(topN) + 1))

    # 8) 출력 포매팅
    def fmt_pct(x):
        return "" if pd.isna(x) else f"{x*100:.2f}%"

    def fmt_num_10k(x):
        return "" if pd.isna(x) else f"{x/10000:,.2f}"

    def fmt_price(x):
        return "" if pd.isna(x) else f"{x:.2f}"

    display = topN.copy()
    for c in ["1주수익률", "3개월수익률", "1년수익률", "5년수익률", "배당수익률", "MDD"]:
        if c in display.columns:
            display[c] = display[c].apply(fmt_pct)
    if "거래량변화율(20일)" in display.columns:
        display["거래량변화율(20일)"] = display["거래량변화율(20일)"].apply(fmt_pct)
    for c in ["현재가", "52주최고가", "52주최저가"]:
        if c in display.columns:
            display[c] = display[c].apply(fmt_price)
    if "20일평균거래대금" in display.columns:
        display["20일평균거래대금"] = display["20일평균거래대금"].apply(fmt_num_10k)
    if "운용보수" in display.columns:
        display["운용보수(%)"] = display["운용보수"].apply(fmt_pct)
    if "AUM" in display.columns:
        display["AUM(억달러)"] = display["AUM"].apply(
            lambda x: "" if pd.isna(x) else f"{x/1e8:,.2f}"
        )

    # 9) 결과 출력
    view_cols = [
        "rank", "티커", "ETF명", "테마", "multi_score",
        "현재가", "52주최고가", "52주최저가",
        "1주수익률", "3개월수익률", "1년수익률",
        "20일변동성", "RSI14", "RSI거리", "거래량변화율(20일)",
        "20일평균거래대금",
        "5년수익률", "5년우상향",
        "MDD", "운용보수(%)", "AUM(억달러)",
        "배당수익률"
    ]
    view_cols = [c for c in view_cols if c in display.columns]

    print("\n" + "="*80)
    print(f"=== ETF 멀티팩터 Top {TOP_N} (거래대금: 만 달러 단위) ===")
    print("="*80)
    print(display[view_cols].to_string(index=False))
    print("="*80 + "\n")

    # 10) 결과 저장
    if AUTO_SAVE_RESULTS:
        Path(RESULTS_DIR).mkdir(exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_file = Path(RESULTS_DIR) / f"etf_top{TOP_N}_{timestamp}.csv"

        # 한줄요약 생성
        today_str = datetime.now().strftime('%Y-%m-%d')
        top3_str = ' '.join(
            f"{i+1}위 {r['티커']}" for i, r in topN.head(3).iterrows()
        )
        valid_cnt = len(df)
        uptrend_cnt = int(topN['5년우상향'].sum()) if '5년우상향' in topN.columns else 0
        theme_counts = topN['테마'].value_counts().head(3)
        theme_str = ' '.join(f"{t}({c})" for t, c in theme_counts.items())
        summary_line = (
            f"# {today_str} ETF 멀티팩터 Top{TOP_N}"
            f" | 분석 {valid_cnt}종목(NYSE/NASDAQ/ARCA/BATS/AMEX)"
            f" | {top3_str}"
            f" | 테마 {theme_str}"
            f" | 5년우상향 {uptrend_cnt}/{len(topN)}"
        )

        # AI 코멘트 생성
        ai_comment = generate_market_summary(topN, "etf", WEIGHTS_ETF)

        # 요약 + CSV 저장
        with open(output_file, 'w', encoding='utf-8-sig', newline='') as f:
            f.write(summary_line + '\n')
            if ai_comment:
                f.write(f"# AI코멘트: {ai_comment}\n")
        display[view_cols].to_csv(
            output_file, index=False, encoding='utf-8', mode='a'
        )
        logger.info(f"결과 저장: {output_file}")

    logger.info("=== 스크리닝 완료 ===")


if __name__ == "__main__":
    main()
