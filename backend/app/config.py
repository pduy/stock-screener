"""Configuration loader."""

from pathlib import Path
import yaml


_config: dict | None = None

CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "shared" / "config.yaml"


def load_config() -> dict:
    global _config
    if _config is None:
        with open(CONFIG_PATH) as f:
            _config = yaml.safe_load(f)
    return _config


def get_etf_symbols() -> list[dict]:
    cfg = load_config()
    result = []
    for category in cfg["etfs"].values():
        result.extend(category)
    # Ensure description field exists
    for item in result:
        item.setdefault("description", None)
    return result


def get_stock_symbols() -> list[dict]:
    cfg = load_config()
    stocks = cfg.get("stocks", [])
    # Ensure description field exists
    for item in stocks:
        item.setdefault("description", None)
    return stocks


def get_known_pe() -> dict[str, float]:
    """Get statically-known P/E values (fallback when Yahoo is rate-limited)."""
    cfg = load_config()
    return cfg.get("known_pe", {})


def get_cache_ttl(category: str) -> float:
    cfg = load_config()
    cache_cfg = cfg.get("cache", {})
    if category in cache_cfg:
        return float(cache_cfg[category])
    # Reasonable defaults
    defaults = {
        "prices_ttl": 3600,
        "fundamentals_ttl": 86400,
        "macro_ttl": 86400,
        "pe_ttl": 43200,
        "holdings_ttl": 86400,
        "info_ttl": 86400,
        "earnings_ttl": 86400,
    }
    return defaults.get(category, 3600)


def get_etf_holdings_config() -> dict[str, list[dict]]:
    """Get ETF holdings configuration for P/E estimation."""
    cfg = load_config()
    return cfg.get("etf_holdings", {})