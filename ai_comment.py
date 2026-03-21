"""
AI 시장 요약 코멘트 생성 모듈

Claude API를 호출하여 Top30 스크리닝 결과 기반 시장 동향 요약을 생성한다.
API 키 미설정 또는 호출 실패 시 빈 문자열을 반환하여 기존 동작에 영향 없음.
"""
import logging
import os

import pandas as pd

from config import CLAUDE_MODEL, CLAUDE_MAX_TOKENS

logger = logging.getLogger(__name__)


def generate_market_summary(top_df: pd.DataFrame, asset_type: str, weights: dict) -> str:
    """
    Top30 데이터를 분석하여 시장 동향 요약 코멘트를 생성한다.

    Args:
        top_df: Top30 스크리닝 결과 DataFrame
        asset_type: "stock" 또는 "etf"
        weights: 멀티팩터 가중치 딕셔너리

    Returns:
        한국어 시장 요약 문자열 (실패 시 빈 문자열)
    """
    # .env 로드
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        logger.warning("python-dotenv 미설치 — .env 파일 로드 스킵")

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        logger.warning("ANTHROPIC_API_KEY 미설정 — AI 코멘트 스킵")
        return ""

    try:
        import anthropic
    except ImportError:
        logger.warning("anthropic 패키지 미설치 — AI 코멘트 스킵")
        return ""

    # 프롬프트용 데이터 추출
    user_prompt = _build_prompt_data(top_df, asset_type, weights)

    asset_label = "주식" if asset_type == "stock" else "ETF"
    system_prompt = (
        f"당신은 미국 {asset_label} 시장을 전문으로 하는 퀀트 애널리스트입니다. "
        f"멀티팩터 스크리닝 결과를 바탕으로 현재 시장의 모멘텀, 섹터 트렌드, "
        f"리스크 환경을 통합하여 투자자에게 실질적인 시사점을 제공하세요. "
        f"반드시 한국어로, 2문장 이내로 작성하세요. "
        f"숫자나 종목명을 최소 1개 이상 포함하여 구체적으로 작성하세요."
    )

    try:
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=CLAUDE_MAX_TOKENS,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        if not response.content:
            logger.warning("Claude API 응답이 비어있음")
            return ""
        comment = response.content[0].text.strip()
        logger.info(f"AI 코멘트 생성 완료 ({len(comment)}자)")
        return comment
    except Exception as e:
        logger.error(f"Claude API 호출 실패: {e}")
        return ""


def _build_prompt_data(top_df: pd.DataFrame, asset_type: str, weights: dict) -> str:
    """프롬프트에 포함할 요약 데이터 문자열을 구성한다."""
    asset_label = "주식" if asset_type == "stock" else "ETF"

    # 상위 5개 종목 (티커 + 1주 수익률)
    top5_parts = []
    for _, row in top_df.head(5).iterrows():
        ticker = row.get("티커", "")
        ret_1w = row.get("1주수익률")
        if pd.notna(ret_1w):
            top5_parts.append(f"{ticker}({ret_1w*100:+.1f}%)")
        else:
            top5_parts.append(ticker)
    top5_str = ", ".join(top5_parts)

    # 섹터/테마 분포
    if asset_type == "stock" and "섹터" in top_df.columns:
        dist = top_df["섹터"].value_counts().head(5)
        dist_str = ", ".join(f"{k}({v})" for k, v in dist.items() if k)
        dist_label = "섹터 분포"
    elif asset_type == "etf" and "테마" in top_df.columns:
        dist = top_df["테마"].value_counts().head(5)
        dist_str = ", ".join(f"{k}({v})" for k, v in dist.items())
        dist_label = "테마 분포"
    else:
        dist_str = "N/A"
        dist_label = "분포"

    # 평균 수익률
    def _mean_pct(col):
        if col in top_df.columns:
            val = top_df[col].mean()
            if pd.notna(val):
                return f"{val*100:.1f}%"
        return "N/A"

    def _mean_raw(col):
        if col in top_df.columns:
            val = top_df[col].mean()
            if pd.notna(val):
                return f"{val:.2f}"
        return "N/A"

    avg_1w = _mean_pct("1주수익률")
    avg_3m = _mean_pct("3개월수익률")
    avg_1y = _mean_pct("1년수익률")

    # 밸류에이션/리스크 지표
    vol_col = "20일변동성(%)" if "20일변동성(%)" in top_df.columns else "20일변동성"
    avg_vol = _mean_pct(vol_col)
    avg_mdd = _mean_pct("MDD")
    avg_per = _mean_raw("PER")

    # 5년 우상향 비율
    uptrend_ratio = "N/A"
    if "5년우상향" in top_df.columns:
        cnt = int(top_df["5년우상향"].sum())
        uptrend_ratio = f"{cnt}/{len(top_df)}"

    lines = [
        f"{asset_label} 멀티팩터 스크리닝 Top 30 결과:",
        f"- 상위 5개 종목(1주 수익률): {top5_str}",
        f"- {dist_label}: {dist_str}",
        f"- 평균 수익률: 1주 {avg_1w} / 3개월 {avg_3m} / 1년 {avg_1y}",
        f"- 평균 변동성(20일): {avg_vol} / 평균 MDD: {avg_mdd}",
    ]

    if asset_type == "stock":
        lines.append(f"- 평균 PER: {avg_per}")

    lines.append(f"- 5년 우상향 비율: {uptrend_ratio}")
    lines.append(
        "\n위 데이터를 바탕으로 현재 시장 모멘텀과 투자 시사점을 2문장으로 요약하세요. "
        "종목명이나 수치를 포함하여 구체적으로 작성하세요."
    )

    return "\n".join(lines)
