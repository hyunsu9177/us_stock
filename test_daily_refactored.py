"""
개별 주식 멀티팩터 스크리닝
(S&P 500 + NASDAQ 100 + S&P 400)

리팩토링 버전:
- 공통 모듈 사용
- 로깅 적용
- 에러 처리 개선
- 병렬 처리
- 결과 자동 저장
"""
import logging
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import numpy as np
import yfinance as yf

from config import (
    MIN_TRADING_DAYS_1Y, MIN_TRADING_DAYS_5Y,
    MIN_DOLLAR_VOL_20_STOCK, UPTREND_5Y_THRESHOLD, UPTREND_5Y_BONUS_STOCK,
    TRADING_DAYS_PER_WEEK, TRADING_DAYS_PER_3MONTHS,
    PER_MIN, PER_MAX, PBR_MIN, PBR_MAX, DIV_YIELD_MIN, DIV_YIELD_MAX,
    DE_RATIO_MAX, BETA_MIN, BETA_MAX, ROE_MIN, ROE_MAX,
    FCF_YIELD_MIN, FCF_YIELD_MAX,
    TOP_N, WEIGHTS_STOCK, MAX_WORKERS, RESULTS_DIR, AUTO_SAVE_RESULTS
)
from utils import (
    fix_symbol, safe_clip, rsi, uptrend_by_regression, calculate_mdd,
    load_sp500, load_nasdaq100, load_sp400,
    calculate_multi_score, format_output_dataframe
)
from data_fetcher import fetch_info_with_retry, extract_dividend_yield_ttm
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
# 개별 주식 분석 함수
# =========================
def analyze_stock(
    symbol: str,
    name_map: dict,
    hist_1y: pd.DataFrame,
    hist_5y: pd.DataFrame
) -> dict:
    """
    개별 주식 분석

    Args:
        symbol: 종목 심볼
        name_map: {심볼: 회사명} 매핑
        hist_1y: 배치 다운로드된 1년 가격 데이터
        hist_5y: 배치 다운로드된 5년 가격 데이터

    Returns:
        분석 결과 딕셔너리 (실패 시 None)
    """
    try:
        # 1) 데이터 검증
        if hist_1y is None or hist_1y.empty or hist_1y.shape[0] < MIN_TRADING_DAYS_1Y:
            logger.debug(f"{symbol}: 1년 거래일수 부족 ({0 if hist_1y is None else hist_1y.shape[0]}일)")
            return None

        close = hist_1y['Close']
        vol = hist_1y['Volume']

        # 2) 유동성 필터
        if close.tail(20).isna().any() or vol.tail(20).isna().any():
            logger.debug(f"{symbol}: 최근 20일 데이터 결측")
            return None

        avg_dollar_vol_20 = float((close.tail(20) * vol.tail(20)).mean())
        if avg_dollar_vol_20 < MIN_DOLLAR_VOL_20_STOCK:
            logger.debug(f"{symbol}: 거래대금 부족 (${avg_dollar_vol_20:,.0f})")
            return None

        # 3) 수익률 계산
        ret_1w = (close.iloc[-1] / close.iloc[-TRADING_DAYS_PER_WEEK] - 1) \
            if len(close) > TRADING_DAYS_PER_WEEK else np.nan
        ret_3m = (close.iloc[-1] / close.iloc[-TRADING_DAYS_PER_3MONTHS] - 1) \
            if len(close) > TRADING_DAYS_PER_3MONTHS else np.nan
        ret_1y = (close.iloc[-1] / close.iloc[0] - 1) if len(close) > 1 else np.nan

        if pd.isna(ret_1w) or pd.isna(ret_3m) or pd.isna(ret_1y):
            logger.debug(f"{symbol}: 수익률 계산 불가")
            return None

        # 4) 변동성
        vol_20d_pct = close.pct_change().tail(20).std() * 100

        # 5) RSI
        rsi14_last = rsi(close).iloc[-1] if len(close) >= 15 else np.nan
        rsi_dist = abs(rsi14_last - 60) if pd.notna(rsi14_last) else np.nan

        # 6) 거래량 변화율
        avg_vol20 = vol.iloc[-21:-1].mean() if len(vol) > 21 else np.nan
        vol_change20 = (vol.iloc[-1] / avg_vol20 - 1) \
            if pd.notna(avg_vol20) and avg_vol20 > 0 else np.nan

        # 7) 5년 팩터
        long_ret_5y, uptrend_5y = np.nan, 0
        if hist_5y is not None and not hist_5y.empty and hist_5y.shape[0] >= MIN_TRADING_DAYS_5Y:
            c5 = hist_5y['Close'].dropna()
            if len(c5) > 260:
                long_ret_5y = (c5.iloc[-1] / c5.iloc[0]) - 1
                ok_reg, slope, r2 = uptrend_by_regression(c5)
                uptrend_5y = int(
                    (pd.notna(long_ret_5y) and (long_ret_5y > UPTREND_5Y_THRESHOLD)) and ok_reg
                )

        # 8) info 데이터 (1회만 조회)
        ticker = yf.Ticker(symbol)
        info = fetch_info_with_retry(symbol)
        sector = info.get('sector', '')
        per = safe_clip(info.get('trailingPE'), lo=PER_MIN, hi=PER_MAX)
        pbr = safe_clip(info.get('priceToBook'), lo=PBR_MIN, hi=PBR_MAX)

        # 9) 배당수익률 (info를 전달하여 중복 호출 방지)
        div_yield_ttm = extract_dividend_yield_ttm(symbol, hist_1y, info=info, ticker=ticker)

        if pd.isna(div_yield_ttm):
            div_yield_ttm = safe_clip(
                info.get('dividendYield'),
                lo=DIV_YIELD_MIN,
                hi=DIV_YIELD_MAX
            )

        eps_g = info.get('earningsQuarterlyGrowth', np.nan)
        rev_g = info.get('revenueGrowth', np.nan)
        pmargin = info.get('profitMargins', np.nan)

        # 10) 신규 팩터 (info에서 추출)
        roe = safe_clip(info.get('returnOnEquity'), lo=ROE_MIN, hi=ROE_MAX)
        de_ratio = safe_clip(info.get('debtToEquity'), hi=DE_RATIO_MAX)
        beta = safe_clip(info.get('beta'), lo=BETA_MIN, hi=BETA_MAX)

        fcf = info.get('freeCashflow')
        mcap = info.get('marketCap')
        fcf_yield = np.nan
        if fcf is not None and mcap is not None and mcap > 0:
            fcf_yield = safe_clip(fcf / mcap, lo=FCF_YIELD_MIN, hi=FCF_YIELD_MAX)

        # 11) 52주 고가 근접도 & MDD (가격 데이터에서 계산)
        high_52w_ratio = float(close.iloc[-1] / close.max()) if len(close) > 0 and close.max() > 0 else np.nan
        mdd_1y = calculate_mdd(close)

        # 12) 가격 정보
        last_price = float(close.iloc[-1]) if len(close) else np.nan
        high_52w = float(close.max()) if len(close) else np.nan
        low_52w = float(close.min()) if len(close) else np.nan

        return {
            '티커': symbol,
            '회사명': name_map.get(symbol, ''),
            '섹터': sector,
            '현재가': last_price,
            '52주최고가': high_52w,
            '52주최저가': low_52w,
            '1주수익률': ret_1w,
            '3개월수익률': ret_3m,
            '1년수익률': ret_1y,
            '20일변동성(%)': vol_20d_pct,
            'RSI14': rsi14_last,
            'RSI거리': rsi_dist,
            '거래량변화율(20일)': vol_change20,
            '5년수익률': long_ret_5y,
            '5년우상향': uptrend_5y,
            'PER': per,
            'PBR': pbr,
            '배당수익률': div_yield_ttm,
            'EPS성장률': eps_g,
            '매출성장률': rev_g,
            '순이익률': pmargin,
            '52주고가근접도': high_52w_ratio,
            'MDD': mdd_1y,
            'ROE': roe,
            '부채비율': de_ratio,
            'FCF수익률': fcf_yield,
            '베타': beta,
            '최근20일평균거래대금': avg_dollar_vol_20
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
    logger.info("=== 개별 주식 멀티팩터 스크리닝 시작 ===")

    # 1) 종목 리스트 로드
    logger.info("종목 리스트 로드 중...")
    try:
        sp500 = load_sp500()
        nas100 = load_nasdaq100()
        sp400 = load_sp400()
    except Exception as e:
        logger.error(f"종목 리스트 로드 실패: {e}")
        return

    logger.info(f"S&P500: {len(sp500)}개 / NASDAQ100: {len(nas100)}개 / S&P400: {len(sp400)}개")

    # 2) 종목 통합 및 중복 제거
    universe = pd.concat([sp500, nas100, sp400], ignore_index=True)
    universe = universe.dropna(subset=['Symbol']).drop_duplicates('Symbol')
    universe['Symbol'] = universe['Symbol'].astype(str).str.strip()
    symbols = universe['Symbol'].tolist()
    symbols_fixed = [fix_symbol(s) for s in symbols]
    name_map = dict(
        zip(
            [fix_symbol(s) for s in universe['Symbol']],
            universe.get('Company', pd.Series(['']*len(universe)))
        )
    )

    logger.info(f"최종 종목 풀(중복 제거): {len(symbols_fixed)}개")

    # 3) 배치 다운로드 (핵심 개선: 개별 API 호출 대신 일괄 다운로드)
    logger.info("1년 데이터 배치 다운로드 중...")
    try:
        batch_1y = yf.download(
            symbols_fixed, period='1y', group_by='ticker',
            threads=True, progress=True
        )
    except Exception as e:
        logger.error(f"1년 배치 다운로드 실패: {e}")
        return

    logger.info("5년 데이터 배치 다운로드 중...")
    try:
        batch_5y = yf.download(
            symbols_fixed, period='5y', group_by='ticker',
            threads=True, progress=True
        )
    except Exception as e:
        logger.error(f"5년 배치 다운로드 실패: {e}")
        return

    # 배치 데이터를 종목별 딕셔너리로 변환
    is_single = len(symbols_fixed) == 1
    hist_1y_dict = {}
    hist_5y_dict = {}

    for sym in symbols_fixed:
        try:
            if is_single:
                hist_1y_dict[sym] = batch_1y.dropna(how='all')
            else:
                df_sym = batch_1y[sym].dropna(how='all') if sym in batch_1y.columns.get_level_values(0) else pd.DataFrame()
                hist_1y_dict[sym] = df_sym
        except (KeyError, TypeError):
            hist_1y_dict[sym] = pd.DataFrame()

        try:
            if is_single:
                hist_5y_dict[sym] = batch_5y.dropna(how='all')
            else:
                df_sym = batch_5y[sym].dropna(how='all') if sym in batch_5y.columns.get_level_values(0) else pd.DataFrame()
                hist_5y_dict[sym] = df_sym
        except (KeyError, TypeError):
            hist_5y_dict[sym] = pd.DataFrame()

    logger.info("배치 다운로드 완료")

    # 4) 병렬 분석 (info/배당 호출만 병렬 처리)
    logger.info(f"종목 분석 중 (병렬 처리, {MAX_WORKERS} workers)...")
    results = []
    completed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(
                analyze_stock, sym, name_map,
                hist_1y_dict.get(sym, pd.DataFrame()),
                hist_5y_dict.get(sym, pd.DataFrame())
            ): sym
            for sym in symbols_fixed
        }

        for future in as_completed(futures):
            symbol = futures[future]
            completed += 1

            if completed % 50 == 0:
                logger.info(f"진행률: {completed}/{len(symbols_fixed)} ({completed/len(symbols_fixed)*100:.1f}%)")

            try:
                result = future.result()
                if result:
                    results.append(result)
            except Exception as e:
                logger.error(f"{symbol}: Future 실행 오류 - {e}")

    logger.info(f"데이터 수집 완료: 총 {len(results)}개 종목")

    if not results:
        logger.error("수집된 유효 데이터가 없습니다.")
        return

    # 5) 데이터프레임 생성 및 전처리
    df = pd.DataFrame(results)

    # 배당수익률 결측치 0 처리 (무배당 종목 포함)
    df['배당수익률'] = df['배당수익률'].fillna(0.0)

    # 6) 랭크 정의
    rank_defs = {
        'rank_1w': ('1주수익률', True),
        'rank_3m': ('3개월수익률', True),
        'rank_1y': ('1년수익률', True),
        'rank_volchg': ('거래량변화율(20일)', True),
        'rank_longret5y': ('5년수익률', True),
        'rank_per': ('PER', False),
        'rank_pbr': ('PBR', False),
        'rank_div': ('배당수익률', True),
        'rank_eps': ('EPS성장률', True),
        'rank_rev': ('매출성장률', True),
        'rank_profit': ('순이익률', True),
        'rank_vol': ('20일변동성(%)', False),
        'rank_rsi': ('RSI거리', False),
        'rank_52whigh': ('52주고가근접도', True),
        'rank_mdd': ('MDD', True),
        'rank_roe': ('ROE', True),
        'rank_de': ('부채비율', False),
        'rank_fcfy': ('FCF수익률', True),
        'rank_beta': ('베타', False),
    }

    # 7) 멀티팩터 스코어 계산
    logger.info("멀티팩터 스코어 계산 중...")
    df = calculate_multi_score(
        df,
        rank_defs,
        WEIGHTS_STOCK,
        uptrend_bonus_col='5년우상향',
        uptrend_bonus_value=UPTREND_5Y_BONUS_STOCK
    )

    # 8) Top N 추출
    top30 = df.sort_values('multi_score', ascending=True).head(TOP_N).reset_index(drop=True)
    top30.insert(0, 'rank', range(1, len(top30) + 1))

    # 9) 출력용 포매팅
    percent_cols = [
        '1주수익률', '3개월수익률', '1년수익률',
        '거래량변화율(20일)', '5년수익률', '배당수익률',
        'EPS성장률', '매출성장률', '순이익률',
        'MDD', 'ROE', 'FCF수익률', '52주고가근접도'
    ]
    price_cols = ['현재가', '52주최고가', '52주최저가']
    large_num_cols = {
        '최근20일평균거래대금': ('최근20일평균거래대금(만달러)', 10_000)
    }

    top_disp = format_output_dataframe(top30, percent_cols, price_cols, large_num_cols)

    # 10) 결과 출력
    print("\n" + "="*80)
    print(f"=== 데일리 멀티팩터 추천 Top {TOP_N} (S&P500 + NASDAQ100 + S&P400) ===")
    print("="*80)

    cols_show = [
        'rank', '티커', '회사명', '섹터', 'multi_score',
        '현재가', '52주최고가', '52주최저가',
        '1주수익률', '3개월수익률', '1년수익률',
        '20일변동성(%)', 'RSI14', 'RSI거리', '거래량변화율(20일)',
        '5년수익률', '5년우상향',
        'PER', 'PBR', '배당수익률', 'EPS성장률', '매출성장률', '순이익률',
        '52주고가근접도', 'MDD', 'ROE', '부채비율', 'FCF수익률', '베타',
        '최근20일평균거래대금(만달러)'
    ]

    print(top_disp[cols_show].to_string(index=False))
    print("="*80 + "\n")

    # 11) 결과 저장
    if AUTO_SAVE_RESULTS:
        Path(RESULTS_DIR).mkdir(exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_file = Path(RESULTS_DIR) / f"daily_top{TOP_N}_{timestamp}.csv"

        # 한줄요약 생성
        today_str = datetime.now().strftime('%Y-%m-%d')
        top3_str = ' '.join(
            f"{i+1}위 {r['티커']}" for i, r in top30.head(3).iterrows()
        )
        valid_cnt = len(df)
        uptrend_cnt = int(top30['5년우상향'].sum()) if '5년우상향' in top30.columns else 0
        sector_counts = top30['섹터'].value_counts().head(3)
        sector_str = ' '.join(f"{s}({c})" for s, c in sector_counts.items() if s)
        # AI 코멘트 생성
        ai_comment = generate_market_summary(top30, "stock", WEIGHTS_STOCK)

        # 서머리 → 별도 txt 파일 저장
        summary_file = output_file.with_suffix('.txt')
        summary_lines = [
            f"{today_str} 주식 멀티팩터 Top{TOP_N}",
            f"분석 {valid_cnt}종목(S&P500+NASDAQ100+S&P400)",
            top3_str,
            f"섹터 {sector_str}",
            f"5년우상향 {uptrend_cnt}/{len(top30)}",
        ]
        if ai_comment:
            summary_lines.append(f"AI코멘트: {ai_comment}")
        with open(summary_file, 'w', encoding='utf-8-sig') as f:
            f.write('\n'.join(summary_lines) + '\n')

        # CSV 저장 (순수 데이터만)
        top_disp[cols_show].to_csv(
            output_file, index=False, encoding='utf-8-sig'
        )
        logger.info(f"결과 저장: {output_file}")
        logger.info(f"서머리 저장: {summary_file}")

    logger.info("=== 스크리닝 완료 ===")


if __name__ == "__main__":
    main()
