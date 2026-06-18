"""Fundamentals screening for individual stocks."""

from app.models import Fundamentals
from app.services.yahoo import get_stock_fundamentals, get_earnings_surprises
from app.config import load_config


def score_fundamentals(fundamentals: Fundamentals) -> int:
    """Score fundamentals for a stock. Max 15 points."""
    cfg = load_config()["fundamentals"]
    score = 0

    # Debt/Equity check
    if fundamentals.debt_equity is not None:
        if fundamentals.debt_equity <= cfg["max_debt_equity"] / 3:
            score += 5
        elif fundamentals.debt_equity <= cfg["max_debt_equity"] / 2:
            score += 3
        elif fundamentals.debt_equity <= cfg["max_debt_equity"]:
            score += 1

    # FCF check
    if fundamentals.fcf_positive:
        score += 4
    elif fundamentals.fcf_positive is False and cfg["require_positive_fcf"]:
        score += 0

    # Earnings surprise check
    if fundamentals.earnings_surprise:
        positive_surprises = sum(1 for s in fundamentals.earnings_surprise if s > 0)
        total = len(fundamentals.earnings_surprise)
        if total > 0:
            ratio = positive_surprises / total
            if ratio >= 1.0:
                score += 4
            elif ratio >= 0.5:
                score += 2
            elif ratio > 0:
                score += 1

    # Profit margin check
    if fundamentals.profit_margin is not None:
        if fundamentals.profit_margin >= 0.15:
            score += 2
        elif fundamentals.profit_margin >= 0.05:
            score += 1

    return min(score, 15)


def get_stock_fundamentals_scored(symbol: str) -> Fundamentals:
    """Get scored fundamentals for a stock."""
    raw = get_stock_fundamentals(symbol)
    surprises = get_earnings_surprises(symbol)

    fundamentals = Fundamentals(
        debt_equity=raw.get("debt_equity"),
        fcf_positive=raw.get("fcf_positive"),
        earnings_surprise=surprises,
        profit_margin=raw.get("profit_margin"),
        score=0,  # placeholder
    )

    fundamentals.score = score_fundamentals(fundamentals)
    return fundamentals