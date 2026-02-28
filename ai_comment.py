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
    prompt_data = _build_prompt_data(top_df, asset_type, weights)

    system_prompt = (
        "당신은 미국 주식 시장 분석 전문가입니다. "
        "주어진 멀티팩터 스크리닝 Top30 데이터를 분석하여 "
        "한국어로 시장 동향 요약을 작성하세요. "
        "반드시 2문장 이내로 작성하세요."
    )

    user_prompt = prompt_data

    try:
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=CLAUDE_MAX_TOKENS,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        comment = response.content[0].text.strip()
        logger.info(f"AI 코멘트 생성 완료 ({len(comment)}자)")
        return comment
    except Exception as e:
        logger.error(f"Claude API 호출 실패: {e}")
        return ""


def _build_prompt_data(top_df: pd.DataFrame, asset_type: str, weights: dict) -> str:
    """프롬프트에 포함할 요약 데이터 문자열을 구성한다."""
    asset_label = "주식" if asset_type == "stock" else "ETF"
    tickers = top_df["티커"].tolist()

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

    avg_1w = _mean_pct("1주수익률")
    avg_3m = _mean_pct("3개월수익률")
    avg_1y = _mean_pct("1년수익률")

    # 5년 우상향 비율
    uptrend_ratio = "N/A"
    if "5년우상향" in top_df.columns:
        cnt = int(top_df["5년우상향"].sum())
        uptrend_ratio = f"{cnt}/{len(top_df)}"

    # 상위 5개 팩터 가중치
    sorted_weights = sorted(weights.items(), key=lambda x: x[1], reverse=True)[:5]
    weight_str = ", ".join(f"{k}({v:.2f})" for k, v in sorted_weights)

    return (
        f"{asset_label} 멀티팩터 스크리닝 Top 30 결과:\n"
        f"- 종목: {', '.join(tickers)}\n"
        f"- {dist_label}: {dist_str}\n"
        f"- 평균 1주수익률: {avg_1w}, 평균 3개월수익률: {avg_3m}, 평균 1년수익률: {avg_1y}\n"
        f"- 5년 우상향 비율: {uptrend_ratio}\n"
        f"- 주요 팩터 가중치: {weight_str}\n"
        f"\n위 데이터를 바탕으로 현재 시장 트렌드와 투자 시사점을 요약해주세요."
    )
