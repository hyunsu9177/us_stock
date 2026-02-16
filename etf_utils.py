"""
ETF 관련 유틸리티 함수들
"""
import re
import html
import logging
import requests

from config import ETF_EXCHANGES, WIKI_USER_AGENT

logger = logging.getLogger(__name__)


# =========================
# ETF 목록 수집
# =========================
def extract_ticker_and_exchange_from_line(line: str) -> tuple:
    """
    텍스트 라인에서 티커와 거래소 정보 추출

    Args:
        line: 텍스트 라인 (예: "iShares Core S&P 500 ETF (NYSE: IVV)")

    Returns:
        (ticker, exchanges): 티커 문자열, 거래소 리스트
    """
    m = re.search(r'\(([^)]*)\)', line)
    if not m:
        return None, []

    tokens = m.group(1).strip().split()
    if not tokens:
        return None, []

    raw_ticker = tokens[-1]
    ticker = re.sub(r'[^A-Z0-9\.\-]', '', raw_ticker)
    exchanges = [e for e in ETF_EXCHANGES if e in m.group(1)]

    return ticker, exchanges


def get_etf_list_by_plain_text() -> tuple:
    """
    Wikipedia에서 ETF 목록 수집 (Plain Text 파싱)

    Returns:
        (etf_tickers, etf_name_map): 티커 리스트, {티커: 이름} 딕셔너리
    """
    url = "https://en.wikipedia.org/wiki/List_of_American_exchange-traded_funds"

    session = requests.Session()
    session.headers.update({"User-Agent": WIKI_USER_AGENT})

    try:
        resp = session.get(url, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"ETF 목록 페이지 로드 실패: {e}")
        return [], {}

    # HTML 태그 제거
    text = re.sub(r'<[^>]+>', '', resp.text)
    lines = text.splitlines()

    # ETF 라인 필터링
    etf_lines = []
    for line in lines:
        if "(" in line and any(x in line for x in ETF_EXCHANGES):
            etf_lines.append(line.strip())

    etf_tickers = []
    etf_name_map = {}

    for etf in etf_lines:
        ticker, exchanges = extract_ticker_and_exchange_from_line(etf)

        # 5자 이상 티커 중 거래소 정보가 있는 것은 제외 (오류 가능성)
        if ticker and len(ticker) >= 5 and exchanges:
            continue

        if ticker:
            etf_tickers.append(ticker)
            etf_name_map[ticker] = html.unescape(etf)

    # 중복 제거 및 정렬
    etf_tickers = list(sorted(set(etf_tickers)))

    logger.info(f"ETF 티커 수집 완료: {len(etf_tickers)}개")
    return etf_tickers, etf_name_map


# =========================
# 레버리지/인버스 ETF 필터링
# =========================
_LEV_INV_PATTERNS = re.compile(
    r"(?:\b(?:Ultra|UltraPro|ProShares|Direxion)\b"
    r"|\b(?:2x|3x|-1x|-2x|-3x)\b"
    r"|\b(?:Bull|Bear|Short|Inverse)\b)",
    re.IGNORECASE
)

_LEV_INV_TICKER_HINTS = {
    "TQQQ", "SQQQ", "QLD", "QID", "UPRO", "SPXL", "SSO", "SDS",
    "SPUU", "TNA", "TZA", "SOXL", "SOXS", "LABU", "LABD",
    "FNGU", "FNGD", "TECL", "TECS", "UDOW", "SDOW",
    "UWM", "TWM", "UYG", "SKF", "UCO", "SCO"
}


def is_leveraged_or_inverse(ticker: str, name: str) -> bool:
    """
    레버리지/인버스 ETF 여부 판단

    Args:
        ticker: 티커 심볼
        name: ETF 이름

    Returns:
        True if 레버리지/인버스 ETF
    """
    t = (ticker or "").upper()

    # 1) 알려진 레버리지/인버스 티커 목록
    if t in _LEV_INV_TICKER_HINTS:
        return True

    # 2) 이름에 레버리지/인버스 관련 키워드 포함
    nm = name or ""
    if _LEV_INV_PATTERNS.search(nm):
        return True

    # 3) 티커가 L 또는 U로 끝나는 경우 (일부 레버리지 ETF)
    if t.endswith(("L", "U")) and len(t) >= 3:
        return True

    return False
