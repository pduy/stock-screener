"""Technical indicator calculation and scoring."""

import numpy as np
import pandas as pd

from app.models import TechnicalSignals
from app.services.yahoo import _get_history
from app.config import load_config


def compute_rsi(prices: pd.Series, period: int = 14) -> float | None:
    """Compute RSI from price series."""
    delta = prices.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)

    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()

    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))

    if len(rsi.dropna()) == 0:
        return None
    return round(float(rsi.dropna().iloc[-1]), 2)


def compute_sma(prices: pd.Series, period: int = 200) -> float | None:
    """Compute simple moving average."""
    sma = prices.rolling(window=period).mean()
    if len(sma.dropna()) == 0:
        return None
    return round(float(sma.dropna().iloc[-1]), 2)


def check_volume_spike(volume: pd.Series, multiplier: float = 2.0) -> bool:
    """Check if latest volume is a spike vs average."""
    if len(volume) < 20:
        return False
    avg_volume = volume.iloc[-20:].mean()
    latest_volume = volume.iloc[-1]
    return latest_volume > avg_volume * multiplier


def score_technicals(symbol: str) -> TechnicalSignals:
    """Compute technical signals for a symbol."""
    cfg = load_config()["technicals"]

    # Reuse 5y history cache from P/E percentile if available, fall back to 2y
    from app.cache import cache as ttl_cache
    hist = ttl_cache.get(f"history_{symbol}_5y_1d")
    if hist is None or (hasattr(hist, 'empty') and hist.empty):
        hist = _get_history(symbol, period="2y", interval="1d")
    if hist is None or hist.empty or len(hist) < cfg["sma_period"]:
        return TechnicalSignals(
            rsi=None,
            rsi_oversold=False,
            below_200sma=False,
            volume_spike=False,
            score=0,
        )

    prices = hist["Close"]
    volume = hist["Volume"]

    # RSI
    rsi = compute_rsi(prices, cfg["rsi_period"])
    rsi_oversold = rsi is not None and rsi < cfg["rsi_oversold"]

    # 200 SMA
    sma_200 = compute_sma(prices, cfg["sma_period"])
    current_price = float(prices.iloc[-1])
    below_200sma = sma_200 is not None and current_price < sma_200

    # Volume spike
    vol_spike = check_volume_spike(volume, cfg["volume_spike_multiplier"])

    # Scoring
    score = 0
    if rsi_oversold:
        score += 5  # Oversold = potential bottom
    if below_200sma:
        score += 5  # Below 200 SMA + showing signs of recovery
    if vol_spike and current_price > float(prices.iloc[-2]):
        score += 5  # Volume spike on green day = institutional buying

    return TechnicalSignals(
        rsi=rsi,
        rsi_oversold=rsi_oversold,
        below_200sma=below_200sma,
        volume_spike=vol_spike,
        score=min(score, 15),
    )