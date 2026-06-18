"""P/E Engine — proper historical P/E percentile computation.

Uses quarterly EPS data (from Alpha Vantage) to compute trailing 12-month EPS
at each point in time, then P/E = Price / Trailing_EPS.

If Alpha Vantage is unavailable or has no data for a symbol, falls back to:
1. Static known P/E from config.yaml
2. Current P/E from Yahoo Finance (rate-limited)
3. Holdings-weighted P/E estimate (for ETFs)
4. Price-only percentile (lowest quality, clearly labeled)
"""

import logging
from typing import Optional

import pandas as pd

from app.cache import cache
from app.config import load_config, get_cache_ttl, get_etf_symbols, get_stock_symbols
from app.services.yahoo import (
    _get_history,
    get_pe_ratio,
    get_current_price,
    estimate_etf_pe_from_holdings,
)
from app.services.alpha_vantage import fetch_quarterly_earnings, compute_trailing_eps

logger = logging.getLogger(__name__)


def compute_proper_pe_percentile(symbol: str) -> Optional[float]:
    """Compute P/E percentile using proper trailing 12-month EPS.

    For each month-end date in the last 5 years:
    1. Get trailing 12-month EPS at that date (sum of previous 4 quarters)
    2. Get price at that date
    3. P/E = Price / Trailing_EPS

    Then: percentile = (% of historical P/Es ≤ current P/E) * 100

    Returns None if EPS data is unavailable.
    """
    cache_key = f"proper_pe_pct_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    # Step 1: Get quarterly earnings
    eps_data = fetch_quarterly_earnings(symbol)
    trailing_eps = compute_trailing_eps(symbol, eps_data)

    if not trailing_eps:
        logger.info(f"No EPS data for {symbol}, cannot compute proper P/E percentile")
        cache.set(cache_key, None, 300)
        return None

    # Step 2: Get monthly price history for 5 years
    hist = _get_history(symbol, period="5y", interval="1mo")
    if hist is None or hist.empty or len(hist) < 12:
        cache.set(cache_key, None, 300)
        return None

    # Step 3: Get current P/E
    known_pe = load_config().get("known_pe", {}).get(symbol)
    if known_pe and known_pe > 0:
        current_pe = known_pe
    else:
        pe_data = get_pe_ratio(symbol)
        current_pe = pe_data.get("trailing_pe")
        if current_pe is None or current_pe <= 0:
            est_pe, _ = estimate_etf_pe_from_holdings(symbol)
            current_pe = est_pe

    if current_pe is None or current_pe <= 0:
        logger.info(f"No current P/E for {symbol}")
        cache.set(cache_key, None, 300)
        return None

    # Step 4: Compute P/E for each month using trailing EPS
    # Map EPS dates to month-end prices
    prices = hist["Close"]
    pes = []

    # Convert price index to date strings for matching
    for eps_date, trailing in trailing_eps.items():
        # eps_date is like "2024-03-31"
        # Find the price closest to this date
        try:
            eps_ts = pd.Timestamp(eps_date)
            # Get the price at or just after this date
            mask = prices.index >= eps_ts
            if mask.any():
                closest_price = float(prices[mask].iloc[0])
                pe_val = closest_price / trailing
                pes.append(pe_val)
        except Exception:
            continue

    if len(pes) < 10:
        logger.info(f"Too few P/E data points ({len(pes)}) for {symbol}")
        cache.set(cache_key, None, 300)
        return None

    # Step 5: Where does current P/E sit?
    import numpy as np
    pes_arr = np.array(pes)
    pes_arr = pes_arr[pes_arr > 0]  # Filter out negative/zero P/Es
    if len(pes_arr) < 10:
        cache.set(cache_key, None, 300)
        return None

    percentile = float((pes_arr <= current_pe).sum() / len(pes_arr) * 100)
    result = round(percentile, 1)
    cache.set(cache_key, result, get_cache_ttl("fundamentals_ttl"))
    logger.info(f"Proper P/E percentile for {symbol}: {result}% (EPS-based, {len(pes_arr)} points, current PE: {current_pe:.1f})")
    return result


def compute_all_pe_percentiles():
    """Recompute P/E percentiles for all configured symbols using proper method.

    Called by the background job scheduler.
    """
    all_symbols = []
    for etf in get_etf_symbols():
        all_symbols.append(etf["symbol"])
    for stock in get_stock_symbols():
        all_symbols.append(stock["symbol"])
    all_symbols = list(dict.fromkeys(all_symbols))

    success = 0
    fallback = 0
    failed = 0

    for i, symbol in enumerate(all_symbols):
        logger.info(f"P/E percentile {i+1}/{len(all_symbols)}: {symbol}")
        result = compute_proper_pe_percentile(symbol)
        if result is not None:
            success += 1
        else:
            # Try the price-ratio approximation as fallback
            try:
                pe_data = get_pe_ratio(symbol)
                current_pe = pe_data.get("trailing_pe")
                if current_pe is None or current_pe <= 0:
                    known_pe = load_config().get("known_pe", {}).get(symbol)
                    if known_pe and known_pe > 0:
                        current_pe = known_pe

                if current_pe and current_pe > 0:
                    fallback_pct = compute_fallback_pe_percentile(symbol, current_pe)
                    if fallback_pct is not None:
                        fallback += 1
                        continue
            except Exception:
                pass
            failed += 1

        # Throttle between symbols
        import time
        time.sleep(1.0)

    logger.info(f"P/E percentile computation complete: {success} proper, {fallback} fallback, {failed} failed")


def compute_fallback_pe_percentile(symbol: str, current_pe: float) -> Optional[float]:
    """Fallback P/E percentile using price-ratio approximation.

    PE(t) ≈ PE(current) × P(t) / P(current)

    This is used when Alpha Vantage EPS data is unavailable.
    """
    cache_key = f"fallback_pe_pct_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        import numpy as np
        hist = _get_history(symbol, period="5y")
        if hist is None or hist.empty or len(hist) < 60:
            return None

        current_price = float(hist["Close"].iloc[-1])
        if current_price <= 0:
            return None

        # Price-ratio P/E: what would P/E have been if earnings were the same as now
        pe_series = current_pe * (hist["Close"] / current_price)
        valid_pes = pe_series.dropna()
        valid_pes = valid_pes[valid_pes > 0]

        if len(valid_pes) < 10:
            return None

        percentile = float((valid_pes <= current_pe).sum() / len(valid_pes) * 100)
        result = round(percentile, 1)
        cache.set(cache_key, result, get_cache_ttl("fundamentals_ttl"))
        return result
    except Exception as e:
        logger.error(f"Error in fallback P/E percentile for {symbol}: {e}")
        return None