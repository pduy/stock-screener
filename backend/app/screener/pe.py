"""P/E percentile calculation and scoring."""

from app.models import ETPEResult
from app.services.yahoo import get_pe_ratio, calculate_pe_percentile, get_current_price, estimate_etf_pe_from_holdings
from app.config import load_config


def score_pe_percentile(percentile: float | None) -> int:
    """Score P/E percentile. Lower percentile = cheaper = higher score."""
    if percentile is None:
        return 0

    cfg = load_config()["pe"]
    cheap_threshold = cfg["cheap_percentile"]

    if percentile <= cheap_threshold * 0.25:
        # Bottom 6.25% — extremely cheap
        return 25
    elif percentile <= cheap_threshold * 0.5:
        return 20
    elif percentile <= cheap_threshold:
        # Below 25th percentile — cheap
        return 15
    elif percentile <= 50:
        return 8
    elif percentile <= 75:
        return 4
    else:
        return 0


def screen_etf_pe(symbol: str, name: str, etf_type: str) -> ETPEResult:
    """Screen an ETF's P/E position in its historical range.
    
    Priority for P/E:
    1. Direct trailing P/E from Yahoo Finance (most accurate)
    2. Weighted average P/E from top holdings (estimated, ~80% coverage)
    3. None (P/E unavailable — e.g. bond/commodity ETFs)
    
    For percentile calculation, uses P/E-based percentile when direct P/E
    is available, None otherwise (no misleading price percentile).
    """
    from app.cache import cache as ttl_cache

    pe_data = get_pe_ratio(symbol)
    current_pe = pe_data.get("trailing_pe")
    forward_pe = pe_data.get("forward_pe")
    pe_estimated = False

    # If direct P/E is unavailable, try estimating from holdings
    if current_pe is None or current_pe <= 0:
        estimated_pe, is_estimated = estimate_etf_pe_from_holdings(symbol)
        if estimated_pe is not None and estimated_pe > 0:
            current_pe = estimated_pe
            pe_estimated = is_estimated

    # P/E percentile — try proper EPS-based first, then price-ratio fallback
    pe_percentile = None
    if current_pe is not None and current_pe > 0:
        # Try proper P/E percentile (uses trailing quarterly EPS from Alpha Vantage)
        try:
            from app.services.pe_engine import compute_proper_pe_percentile
            pe_percentile = compute_proper_pe_percentile(symbol)
        except Exception:
            pass
        # Fallback to price-ratio P/E percentile
        if pe_percentile is None:
            pe_percentile = calculate_pe_percentile(symbol, current_pe=current_pe)

    # Get price
    price = get_current_price(symbol)

    return ETPEResult(
        symbol=symbol,
        name=name,
        type=etf_type,
        current_pe=current_pe,
        pe_percentile=pe_percentile,
        forward_pe=forward_pe,
        price=price,
        pe_estimated=pe_estimated,
    )