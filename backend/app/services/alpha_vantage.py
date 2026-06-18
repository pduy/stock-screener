"""Alpha Vantage service for earnings data (quarterly EPS).

Provides historical quarterly EPS which is critical for computing
proper P/E percentiles using trailing 12-month EPS.
"""

import logging
import os
from typing import Optional

import httpx

from app.cache import cache
from app.config import get_cache_ttl

logger = logging.getLogger(__name__)

ALPHA_VANTAGE_BASE = "https://www.alphavantage.co/query"


def _get_api_key() -> str:
    key = os.environ.get("ALPHA_VANTAGE_API_KEY", "")
    if not key or key == "your_alpha_vantage_api_key_here":
        return ""
    return key


def fetch_quarterly_earnings(symbol: str) -> list[dict] | None:
    """Fetch quarterly earnings (EPS) from Alpha Vantage.

    Returns a list of dicts:
        [{
            "fiscalDateEnding": "2024-03-31",
            "reportedEPS": 1.53,
            "estimatedEPS": 1.51,
            "surprise": 0.02,
            "surprisePercentage": "1.325",
        }, ...]

    Most recent quarter first.
    Cached for 24 hours.
    """
    api_key = _get_api_key()
    if not api_key:
        logger.debug(f"Alpha Vantage API key not set, skipping EPS for {symbol}")
        return None

    cache_key = f"av_earnings_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        params = {
            "function": "EARNINGS",
            "symbol": symbol,
            "apikey": api_key,
        }
        resp = httpx.get(ALPHA_VANTAGE_BASE, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        quarterly = data.get("quarterlyEarnings", [])
        if not quarterly:
            logger.debug(f"No quarterly earnings from AV for {symbol}")
            cache.set(cache_key, [], 300)  # Cache empty for 5 min
            return None

        # Parse and normalize
        earnings = []
        for q in quarterly:
            try:
                earnings.append({
                    "date": q.get("fiscalDateEnding", ""),
                    "reportedEPS": float(q["reportedEPS"]) if q.get("reportedEPS") else None,
                    "estimatedEPS": float(q["estimatedEPS"]) if q.get("estimatedEPS") else None,
                })
            except (ValueError, TypeError, KeyError):
                continue

        if earnings:
            cache.set(cache_key, earnings, get_cache_ttl("fundamentals_ttl"))
            logger.info(f"Alpha Vantage: got {len(earnings)} quarterly EPS for {symbol}")
            return earnings

        cache.set(cache_key, [], 300)
        return None

    except Exception as e:
        logger.warning(f"Alpha Vantage earnings failed for {symbol}: {e}")
        return None


def compute_trailing_eps(symbol: str, eps_data: list[dict] | None = None) -> dict[str, float] | None:
    """Compute trailing 12-month EPS at each quarterly date.

    Returns dict mapping fiscal date -> trailing 12M EPS (sum of last 4 quarters).
    E.g. {"2024-03-31": 5.12, "2023-12-31": 4.89, ...}

    This is the core data needed for proper historical P/E computation:
    P/E(date) = Price(date) / Trailing_EPS(date)
    """
    if eps_data is None:
        eps_data = fetch_quarterly_earnings(symbol)

    if not eps_data or len(eps_data) < 4:
        return None

    # eps_data is most recent first; we need it chronological
    eps_by_date = {}
    for e in eps_data:
        if e.get("date") and e.get("reportedEPS") is not None:
            eps_by_date[e["date"]] = e["reportedEPS"]

    if len(eps_by_date) < 4:
        return None

    # Sort dates chronologically
    dates = sorted(eps_by_date.keys())

    # Compute trailing 12M EPS (sum of 4 quarters) at each date where we have 4 quarters
    trailing_eps = {}
    for i in range(3, len(dates)):
        q1 = eps_by_date.get(dates[i - 3], 0)
        q2 = eps_by_date.get(dates[i - 2], 0)
        q3 = eps_by_date.get(dates[i - 1], 0)
        q4 = eps_by_date.get(dates[i], 0)

        trailing = q1 + q2 + q3 + q4
        if trailing > 0:
            trailing_eps[dates[i]] = round(trailing, 4)

    return trailing_eps if trailing_eps else None