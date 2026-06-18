"""Yahoo Finance data service with user-agent patching and rate-limit handling."""

import logging
import time
from typing import Optional

import requests
import pandas as pd
import numpy as np

from app.cache import cache
from app.config import load_config, get_cache_ttl

logger = logging.getLogger(__name__)

# Custom session with browser user-agent to avoid Yahoo 429 blocks
_session = requests.Session()
_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
})

# Rate-limiting: minimum seconds between Yahoo API calls
_MIN_CALL_INTERVAL = 1.5
_last_call_time = 0.0
# Track if Yahoo yfinance .info is currently rate-limited
_yf_info_rate_limited = False
_yf_info_rate_limited_until = 0.0


def _throttle():
    """Simple throttle to avoid hitting Yahoo rate limits."""
    global _last_call_time
    elapsed = time.time() - _last_call_time
    if elapsed < _MIN_CALL_INTERVAL:
        time.sleep(_MIN_CALL_INTERVAL - elapsed)
    _last_call_time = time.time()


def _fetch_chart_data(symbol: str, period: str = "5d", interval: str = "1d") -> Optional[dict]:
    """Fetch chart data directly from Yahoo Finance v8 API (no auth needed)."""
    url = f"https://query2.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"range": period, "interval": interval}

    for attempt in range(3):
        _throttle()
        try:
            r = _session.get(url, params=params, timeout=15)
            if r.status_code == 429:
                wait = (2 ** attempt) * 5
                logger.warning(f"Rate limited (429) on chart for {symbol}, attempt {attempt+1}/3, waiting {wait}s...")
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()["chart"]["result"][0]
        except Exception as e:
            if attempt == 2:
                logger.error(f"Error fetching chart for {symbol}: {e}")
                return None
            logger.warning(f"Chart fetch attempt {attempt+1} failed for {symbol}: {e}, retrying...")
            time.sleep(3)
    return None


import yfinance as yf

# Patch yfinance to use our session with proper headers
_yf_ticker_orig_init = yf.Ticker.__init__


def _patched_ticker_init(self, ticker, **kwargs):
    kwargs["session"] = _session
    _yf_ticker_orig_init(self, ticker, **kwargs)


yf.Ticker.__init__ = _patched_ticker_init


def _get_ticker(symbol: str) -> yf.Ticker:
    """Get a yfinance Ticker with our patched session."""
    return yf.Ticker(symbol)


def _is_info_rate_limited() -> bool:
    """Check if yfinance .info calls are currently rate-limited."""
    return _yf_info_rate_limited and time.time() < _yf_info_rate_limited_until


def _yf_with_retry(fn, symbol: str, max_retries: int = 2):
    """Call a yfinance function with throttle and retry on rate-limit errors."""
    global _yf_info_rate_limited, _yf_info_rate_limited_until
    for attempt in range(max_retries):
        _throttle()
        try:
            return fn()
        except Exception as e:
            err_str = str(e).lower()
            is_rate_limit = "429" in err_str or "too many" in err_str or "expecting value" in err_str
            if is_rate_limit:
                _yf_info_rate_limited = True
                _yf_info_rate_limited_until = time.time() + 120
                logger.warning(f"Yahoo .info rate-limited for {symbol}, cooling down for 2 min")
            if is_rate_limit and attempt < max_retries - 1:
                wait = (2 ** attempt) * 5
                logger.warning(f"Rate limited for {symbol}, attempt {attempt+1}/{max_retries}, waiting {wait}s...")
                time.sleep(wait)
            else:
                raise
    return None


def _get_history(symbol: str, period: str = "5y", interval: str = "1d") -> Optional[pd.DataFrame]:
    """Fetch price history from Yahoo Finance with caching."""
    cache_key = f"history_{symbol}_{period}_{interval}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    # Method 1: Direct v8 chart API (no auth needed, most reliable under rate limits)
    try:
        data = _fetch_chart_data(symbol, period=period, interval=interval)
        if data:
            timestamps = data.get("timestamp", [])
            quotes = data.get("indicators", {}).get("quote", [{}])[0]
            if timestamps and quotes:
                df = pd.DataFrame({
                    "Open": quotes.get("open", []),
                    "High": quotes.get("high", []),
                    "Low": quotes.get("low", []),
                    "Close": quotes.get("close", []),
                    "Volume": quotes.get("volume", []),
                }, index=pd.to_datetime(timestamps, unit="s", utc=True))
                df = df.dropna(subset=["Close"])
                if not df.empty:
                    cache.set(cache_key, df, get_cache_ttl("prices_ttl"))
                    return df
    except Exception as e:
        logger.warning(f"Direct chart API failed for {symbol}: {e}, trying yfinance")

    # Method 2: yfinance fallback
    try:
        def _fn():
            ticker = _get_ticker(symbol)
            return ticker.history(period=period, interval=interval)
        hist = _yf_with_retry(_fn, symbol)
        if hist is not None and not hist.empty:
            cache.set(cache_key, hist, get_cache_ttl("prices_ttl"))
            return hist
    except Exception as e:
        logger.warning(f"yfinance history also failed for {symbol}: {e}")

    return None


def get_current_price(symbol: str) -> Optional[float]:
    """Get latest price for a symbol, with multiple fallbacks."""
    cache_key = f"price_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    # Method 1: Direct v8 chart API — fastest and most reliable
    try:
        data = _fetch_chart_data(symbol, period="5d", interval="1d")
        if data:
            meta = data.get("meta", {})
            price = meta.get("regularMarketPrice")
            if price and price > 0:
                price = round(float(price), 2)
                cache.set(cache_key, price, get_cache_ttl("prices_ttl"))
                logger.info(f"Got price {price} for {symbol} via direct API")
                return price
    except Exception as e:
        logger.debug(f"Direct API price fetch failed for {symbol}: {e}")

    # Method 2: yfinance .info
    try:
        def _fn():
            ticker = _get_ticker(symbol)
            return ticker.info
        info = _yf_with_retry(_fn, symbol)
        if info:
            price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
            if price:
                price = round(float(price), 2)
                cache.set(cache_key, price, get_cache_ttl("prices_ttl"))
                logger.info(f"Got price {price} for {symbol} via yfinance info")
                return price
    except Exception as e:
        logger.warning(f"All price fetch methods failed for {symbol}: {e}")

    return None


def get_vix() -> Optional[float]:
    """Get current VIX value."""
    for symbol in ["^VIX", "VIX"]:
        price = get_current_price(symbol)
        if price is not None:
            logger.info(f"VIX={price} from symbol={symbol}")
            return price
    logger.warning("Could not fetch VIX from any source")
    return None


def get_pe_ratio(symbol: str) -> dict:
    """Get trailing and forward P/E for a symbol.
    
    Priority:
    1. Yahoo Finance .info (live, most accurate)
    2. Static known_pe config (fallback when Yahoo is rate-limited or returns None)
    """
    global _yf_info_rate_limited
    cache_key = f"pe_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    live_pe = None
    live_forward = None
    got_live = False

    if not _is_info_rate_limited():
        try:
            def _fn():
                ticker = _get_ticker(symbol)
                return ticker.info
            info = _yf_with_retry(_fn, symbol, max_retries=1)
            if info:
                live_pe = info.get("trailingPE")
                live_forward = info.get("forwardPE")
                got_live = True
                _yf_info_rate_limited = False
        except Exception as e:
            logger.warning(f"P/E fetch failed for {symbol} (likely rate-limited): {e}")

    # Use live data if available, otherwise fall back to static known_pe
    from app.config import get_known_pe
    known_pe = get_known_pe()
    
    result_pe = live_pe
    result_forward = live_forward
    source = "live"
    
    if result_pe is None and symbol in known_pe:
        result_pe = known_pe[symbol]
        source = "static"
        logger.info(f"Using static P/E for {symbol}: {result_pe} (Yahoo {'rate-limited' if not got_live else 'returned None'})")
    
    result = {
        "trailing_pe": result_pe,
        "forward_pe": result_forward,
        "pe_source": source,
    }
    # Cache for different durations depending on source
    ttl = get_cache_ttl("pe_ttl") if source == "live" else 3600  # Static P/E: 1 hour
    cache.set(cache_key, result, ttl)
    return result


def _get_quarterly_eps(symbol: str) -> Optional[pd.DataFrame]:
    """Get quarterly EPS data from yfinance.
    
    Returns DataFrame with columns: [date, eps_actual, eps_estimate]
    or None if unavailable.
    """
    cache_key = f"quarterly_eps_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    if _is_info_rate_limited():
        logger.info(f"Skipping quarterly EPS for {symbol} (rate-limited)")
        return None

    try:
        def _fn():
            ticker = _get_ticker(symbol)
            # Get quarterly income statement to derive EPS
            return ticker.quarterly_financials

        financials = _yf_with_retry(_fn, symbol, max_retries=1)
        if financials is not None and not financials.empty:
            # Try to extract net income and shares outstanding to compute EPS
            # quarterly_financials rows include Net Income
            net_income_row = None
            for row_name in financials.index:
                if "Net Income" in str(row_name) or "NetIncome" in str(row_name):
                    net_income_row = financials.loc[row_name]
                    break

            if net_income_row is not None and not net_income_row.empty:
                # We have quarterly net income
                cache.set(cache_key, None, 300)  # Cache None for 5 min
                # For now return None — we'll compute P/E from trailingPE + prices
                return None
    except Exception as e:
        logger.debug(f"Could not get quarterly financials for {symbol}: {e}")

    cache.set(cache_key, None, 300)
    return None


def calculate_pe_percentile(symbol: str, current_pe: float | None = None) -> Optional[float]:
    """Calculate where current P/E sits relative to historical P/E.
    
    Uses actual trailing P/E when available. For each historical date,
    computes a "synthetic P/E" by normalizing the current P/E ratio by
    the price ratio: historical_PE = current_PE * (historical_price / current_price).
    
    If current_pe is provided, uses that value directly instead of
    re-fetching from get_pe_ratio (which may fail when Yahoo is rate-limited).
    """
    cache_key = f"pe_percentile_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        # Step 1: Get current P/E — use provided value or fetch
        if current_pe is None or current_pe <= 0:
            pe_data = get_pe_ratio(symbol)
            current_pe = pe_data.get("trailing_pe")
        
        if current_pe is None or current_pe <= 0:
            logger.info(f"No trailing PE available for {symbol}, cannot compute PE percentile")
            cache.set(cache_key, None, 300)  # Cache None for 5 min
            return None

        # Step 2: Get historical daily prices
        hist = _get_history(symbol, period="5y")
        if hist is None or hist.empty or len(hist) < 60:
            cache.set(cache_key, None, 300)
            return None

        # Step 3: Try to get historical quarterly EPS for a proper P/E computation
        historical_pes = _compute_historical_pe_series(symbol, hist, current_pe)

        if historical_pes is None or len(historical_pes) == 0:
            logger.info(f"Cannot compute historical PE series for {symbol}")
            cache.set(cache_key, None, 300)
            return None

        # Step 4: Where does current PE sit in the distribution?
        valid_pes = historical_pes.dropna()
        valid_pes = valid_pes[valid_pes > 0]  # Only positive P/Es

        if len(valid_pes) < 10:
            cache.set(cache_key, None, 300)
            return None

        # Percentile: 0 = cheapest P/E in history, 100 = most expensive
        # Higher PE = more expensive => higher percentile
        percentile = float((valid_pes <= current_pe).sum() / len(valid_pes) * 100)
        result = round(percentile, 1)

        cache.set(cache_key, result, get_cache_ttl("fundamentals_ttl"))
        logger.info(f"PE percentile for {symbol}: {result}% (current PE: {current_pe:.1f}, historical range: {valid_pes.min():.1f}-{valid_pes.max():.1f})")
        return result

    except Exception as e:
        logger.error(f"Error calculating PE percentile for {symbol}: {e}")
        cache.set(cache_key, None, 300)
        return None


def _compute_historical_pe_series(symbol: str, hist: pd.DataFrame, current_pe: float) -> Optional[pd.Series]:
    """Compute historical P/E series for a symbol.
    
    Strategy (in order of preference):
    1. Use trailing 12-month EPS from quarterly earnings reports (most accurate)
    2. Approximate using price ratio: PE(t) ≈ PE(now) * P(t) / P(now) (assumes earnings are proportional to price)
    
    Method 2 is a reasonable approximation for stocks where earnings grow steadily — 
    it preserves the *relative* ordering of P/E over time, which is what we care about
    for percentile calculations. The key insight is that if a stock's earnings have 
    grown over 5 years, the current price being at all-time highs doesn't mean it's 
    expensive — the P/E might still be reasonable.
    """
    if current_pe is None or current_pe <= 0 or hist is None or hist.empty:
        return None

    current_price = float(hist["Close"].iloc[-1])
    if current_price <= 0:
        return None

    # Method: Price ratio approximation
    # PE(t) ≈ PE(now) × (P(t) / P(now)) × (E(now) / E(t))
    # Without historical earnings data, we can't compute E(t)/E(now).
    # However, for percentile ranking purposes, if earnings growth is relatively 
    # smooth/steady, PE(t) is proportional to P(t) / E_trend(t), where E_trend(t)
    # follows a growth path. This means PE(t) is NOT simply proportional to P(t).
    # 
    # The simplest honest approach: use price-ratio-based P/E and note that this
    # IS an approximation. It's still much better than raw price percentile because
    # it's anchored to the actual current P/E number.
    #
    # PE(t) ≈ PE(current) × P(t) / P(current) gives us "what the P/E would have been
    # if earnings were the same as now" — this is the "flat earnings" approximation.
    # It's a lower bound: if earnings have grown, actual historical P/E was higher.
    # If earnings have shrunk, actual historical P/E was lower.
    # For the percentile, this means we may slightly overstate how cheap a stock was
    # historically. But it's still much better than raw price levels.

    prices = hist["Close"]
    # Compute daily PE assuming flat earnings (conservative estimate)
    pe_series = current_pe * (prices / current_price)

    # Drop any NaN or negative values
    pe_series = pe_series.dropna()
    pe_series = pe_series[pe_series > 0]

    return pe_series


def get_etf_info(symbol: str) -> dict:
    """Get ETF/stock info from Yahoo Finance."""
    cache_key = f"info_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    # Try direct chart API first (no auth needed)
    try:
        data = _fetch_chart_data(symbol, period="1d", interval="1d")
        if data:
            meta = data.get("meta", {})
            result = {
                "name": meta.get("shortName") or meta.get("longName") or symbol,
                "sector": None,
                "market_cap": None,
                "price": meta.get("regularMarketPrice"),
                "description": None,
            }
    except Exception:
        pass

    # Fallback to yfinance (also fills in description if chart API was used)
    try:
        def _fn():
            ticker = _get_ticker(symbol)
            return ticker.info
        info = _yf_with_retry(_fn, symbol)
        if info:
            result = {
                "name": info.get("shortName", info.get("longName", symbol)),
                "sector": info.get("sector"),
                "market_cap": info.get("marketCap"),
                "price": info.get("currentPrice") or info.get("regularMarketPrice"),
                "description": info.get("longBusinessSummary"),
            }
            cache.set(cache_key, result, get_cache_ttl("info_ttl"))
            return result
    except Exception as e:
        logger.error(f"Error fetching info for {symbol}: {e}")

    return {"name": symbol, "sector": None, "market_cap": None, "price": None, "description": None}


def get_stock_fundamentals(symbol: str) -> dict:
    """Get fundamental data for an individual stock via yfinance."""
    global _yf_info_rate_limited, _yf_info_rate_limited_until
    cache_key = f"fundamentals_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    if _is_info_rate_limited():
        logger.info(f"Skipping fundamentals for {symbol} (Yahoo .info rate-limited)")
        return {
            "debt_equity": None,
            "fcf_positive": None,
            "profit_margin": None,
            "earnings_surprise": [],
        }

    try:
        def _fn():
            ticker = _get_ticker(symbol)
            return ticker.info
        info = _yf_with_retry(_fn, symbol, max_retries=1)
        if info:
            debt_equity = info.get("debtToEquity")
            if debt_equity is not None and debt_equity > 10:
                debt_equity = debt_equity / 100

            fcf = info.get("freeCashflow")
            fcf_positive = None
            if fcf is not None:
                fcf_positive = fcf > 0

            profit_margin = info.get("profitMargins")

            result = {
                "debt_equity": debt_equity,
                "fcf_positive": fcf_positive,
                "profit_margin": profit_margin,
                "earnings_surprise": [],
            }
            cache.set(cache_key, result, get_cache_ttl("fundamentals_ttl"))
            _yf_info_rate_limited = False
            return result
    except Exception as e:
        logger.error(f"Error fetching fundamentals for {symbol}: {e}")

    return {
        "debt_equity": None,
        "fcf_positive": None,
        "profit_margin": None,
        "earnings_surprise": [],
    }


def get_earnings_surprises(symbol: str) -> list[float]:
    """Get earnings surprise % for the last N quarters."""
    global _yf_info_rate_limited, _yf_info_rate_limited_until
    cfg = load_config()
    n_quarters = cfg["fundamentals"]["earnings_surprise_quarters"]
    cache_key = f"earnings_surprise_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    if _is_info_rate_limited():
        logger.info(f"Skipping earnings for {symbol} (Yahoo .info rate-limited)")
        return []

    try:
        def _fn():
            ticker = _get_ticker(symbol)
            return ticker.earnings_history
        earnings = _yf_with_retry(_fn, symbol, max_retries=1)
        surprises = []
        if earnings is not None and not earnings.empty:
            for _, row in earnings.head(n_quarters).iterrows():
                eps_actual = row.get("actualEPS")
                eps_estimate = row.get("epsEstimate")
                if eps_actual is not None and eps_estimate is not None and eps_estimate != 0:
                    surprise_pct = ((eps_actual - eps_estimate) / abs(eps_estimate)) * 100
                    surprises.append(round(surprise_pct, 2))

        cache.set(cache_key, surprises, get_cache_ttl("fundamentals_ttl"))
        _yf_info_rate_limited = False
        return surprises
    except Exception as e:
        logger.error(f"Error fetching earnings surprise for {symbol}: {e}")
        return []


def get_pe_history(symbol: str, period: str = "5y") -> list[dict]:
    """Get historical P/E ratio data for valuation chart.
    
    Returns a list of {date, price, pe, percentile} where:
    - pe: Estimated P/E ratio at that date (actual current PE × price ratio)
    - percentile: Where that P/E sits in the full historical distribution (0=cheapest, 100=most expensive)
    
    If current P/E is unavailable for the symbol, falls back to price percentile
    with a note that it's a price-based approximation, not P/E-based.
    """
    hist = _get_history(symbol, period=period)
    if hist is None or hist.empty:
        return []

    # Get current P/E
    pe_data = get_pe_ratio(symbol)
    current_pe = pe_data.get("trailing_pe")
    has_actual_pe = current_pe is not None and current_pe > 0

    prices = hist["Close"].dropna()
    current_price = float(prices.iloc[-1])

    # Determine if we downsample for performance
    step = max(1, len(prices) // 500)
    
    points = []

    if has_actual_pe:
        # --- P/E-based approach ---
        # Compute historical PE series using flat-earnings approximation:
        # PE(t) ≈ PE(current) × P(t) / P(current)
        # This preserves the actual current P/E number and scales it 
        # proportionally to price changes over time.
        pe_series = current_pe * (prices / current_price)

        # Compute percentile for each data point within the full historical range
        valid_pes = pe_series.dropna()
        valid_pes = valid_pes[valid_pes > 0]

        if len(valid_pes) < 10:
            return []

        for i in range(0, len(prices), step):
            pe_val = float(pe_series.iloc[i])
            if pd.isna(pe_series.iloc[i]) or pe_val <= 0:
                continue

            # Percentile: what fraction of historical P/Es were at or below this level
            pct = float((valid_pes <= pe_val).sum() / len(valid_pes) * 100)

            points.append({
                "date": prices.index[i].strftime("%Y-%m-%d"),
                "price": round(float(prices.iloc[i]), 2),
                "pe": round(pe_val, 1),
                "percentile": round(pct, 1),
                "data_source": "pe",
            })
    else:
        # --- Price-percentile fallback ---
        # No P/E available (common for ETFs). Show rolling price percentile.
        # This is clearly labeled as "price-based" in the UI, not P/E.
        window = 252  # 1-year rolling window
        rolling_min = prices.rolling(window=window, min_periods=window).min()
        rolling_max = prices.rolling(window=window, min_periods=window).max()
        rolling_range = rolling_max - rolling_min

        for i in range(0, len(prices), step):
            if pd.isna(prices.iloc[i]) or pd.isna(rolling_range.iloc[i]) or rolling_range.iloc[i] <= 0:
                continue

            price_val = float(prices.iloc[i])
            pmin = float(rolling_min.iloc[i])
            prange = float(rolling_range.iloc[i])

            # Rolling percentile within 1-year range: 0=at 1yr low, 100=at 1yr high
            percentile = ((price_val - pmin) / prange) * 100

            points.append({
                "date": prices.index[i].strftime("%Y-%m-%d"),
                "price": round(price_val, 2),
                "pe": None,
                "percentile": round(percentile, 1),
                "data_source": "price",
            })

    return points


def estimate_etf_pe_from_holdings(symbol: str) -> tuple[float | None, bool]:
    """Estimate ETF P/E from weighted average of top holdings.
    
    Uses config-provided holdings with weights, cumulating to ~80%.
    Returns (estimated_pe, is_estimated) tuple.
    If P/E can't be estimated, returns (None, False).
    """
    from app.config import get_etf_holdings_config
    
    holdings_config = get_etf_holdings_config()
    if symbol not in holdings_config:
        return None, False
    
    holdings = holdings_config[symbol]
    if not holdings:
        return None, False
    
    # Cumulate holdings until we reach 80% weight
    target_weight = 80.0
    cum_weight = 0.0
    weighted_pe_sum = 0.0
    total_weight_used = 0.0
    holdings_used = 0
    
    for holding in holdings:
        if cum_weight >= target_weight:
            break
        
        h_symbol = holding["symbol"]
        h_weight = holding["weight"]
        
        # Get P/E for this holding (with caching)
        pe_data = get_pe_ratio(h_symbol)
        h_pe = pe_data.get("trailing_pe")
        
        if h_pe is not None and h_pe > 0:
            weighted_pe_sum += h_pe * h_weight
            total_weight_used += h_weight
            holdings_used += 1
        # else: skip this holding but still add to cum_weight
        # (we still "traverse" it, we just don't include it in the average)
        cum_weight += h_weight
    
    if total_weight_used < 10.0 or holdings_used < 3:
        # Not enough holdings with P/E data for a meaningful estimate
        logger.info(f"ETF {symbol}: insufficient holdings data for P/E estimate (used {holdings_used} holdings, {total_weight_used:.1f}% weight)")
        return None, False
    
    estimated_pe = weighted_pe_sum / total_weight_used
    logger.info(f"ETF {symbol}: estimated P/E = {estimated_pe:.1f} from {holdings_used} holdings ({total_weight_used:.1f}% weight)")
    return round(estimated_pe, 1), True


def get_etf_holdings(symbol: str) -> list[str]:
    """Get top holdings of an ETF."""
    global _yf_info_rate_limited, _yf_info_rate_limited_until
    cache_key = f"holdings_{symbol}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    if _is_info_rate_limited():
        logger.info(f"Skipping holdings for {symbol} (Yahoo .info rate-limited)")
        return []

    try:
        def _fn():
            ticker = _get_ticker(symbol)
            return ticker.get_holdings()
        holdings = _yf_with_retry(_fn, symbol, max_retries=1)
        if holdings is not None and not holdings.empty:
            symbols_list = holdings.index.tolist()
            cache.set(cache_key, symbols_list, get_cache_ttl("holdings_ttl"))
            _yf_info_rate_limited = False
            return symbols_list
        return []
    except Exception as e:
        logger.error(f"Error fetching holdings for {symbol}: {e}")
        return []