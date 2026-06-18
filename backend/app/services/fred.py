"""FRED macro data service."""

from typing import Optional

from fredapi import Fred

from app.cache import cache
from app.config import load_config, get_cache_ttl

import os


def _get_fred_client() -> Fred:
    api_key = os.environ.get("FRED_API_KEY", "")
    if not api_key:
        raise ValueError("FRED_API_KEY environment variable not set")
    return Fred(api_key=api_key)


def get_yield_curve_spread() -> Optional[float]:
    """Get 10Y-2Y Treasury spread (basis points). Negative = inverted."""
    cache_key = "macro_yield_curve"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        fred = _get_fred_client()
        series = fred.get_series("T10Y2Y", observation_start="2024-01-01")
        if series.empty:
            return None
        value = float(series.iloc[-1])
        cache.set(cache_key, value, get_cache_ttl("macro_ttl"))
        return value
    except Exception as e:
        print(f"Error fetching yield curve: {e}")
        return None


def get_fed_funds_rate() -> Optional[float]:
    """Get current Fed Funds rate."""
    cache_key = "macro_fed_funds"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        fred = _get_fred_client()
        series = fred.get_series("FEDFUNDS", observation_start="2024-01-01")
        if series.empty:
            return None
        value = float(series.iloc[-1])
        cache.set(cache_key, value, get_cache_ttl("macro_ttl"))
        return value
    except Exception as e:
        print(f"Error fetching fed funds rate: {e}")
        return None


def get_cpi_trend() -> Optional[float]:
    """Get latest CPI YoY change percentage."""
    cache_key = "macro_cpi"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        fred = _get_fred_client()
        series = fred.get_series("CPIAUCSL", observation_start="2023-01-01")
        if series.empty or len(series) < 13:
            return None
        # YoY change
        current = float(series.iloc[-1])
        year_ago = float(series.iloc[-13])
        yoy = ((current - year_ago) / year_ago) * 100
        result = round(yoy, 2)
        cache.set(cache_key, result, get_cache_ttl("macro_ttl"))
        return result
    except Exception as e:
        print(f"Error fetching CPI: {e}")
        return None