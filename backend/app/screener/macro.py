"""Macro signal scoring."""

from app.models import MacroSignal, MacroSummary
from app.services.fred import get_yield_curve_spread, get_fed_funds_rate, get_cpi_trend


def score_yield_curve(spread: float | None) -> MacroSignal:
    """Score yield curve signal. Positive spread = normal, negative = inverted."""
    if spread is None:
        return MacroSignal(name="Yield Curve", value=None, trend="neutral", score=5)

    if spread > 1.0:
        trend = "favorable"  # Normal/steep = good for equities
        score = 10
    elif spread > 0:
        trend = "neutral"
        score = 7
    elif spread > -0.5:
        trend = "unfavorable"  # Mildly inverted
        score = 5
    else:
        trend = "unfavorable"  # Deeply inverted
        score = 3

    return MacroSignal(name="Yield Curve", value=round(spread, 2), trend=trend, score=score)


def score_fed_funds(rate: float | None) -> MacroSignal:
    """Score Fed Funds rate. Rising = headwind, falling = tailwind."""
    if rate is None:
        return MacroSignal(name="Fed Funds Rate", value=None, trend="neutral", score=5)

    # Simplified: lower rates more favorable
    if rate <= 2.0:
        trend = "favorable"
        score = 12
    elif rate <= 4.0:
        trend = "neutral"
        score = 7
    elif rate <= 5.5:
        trend = "unfavorable"
        score = 4
    else:
        trend = "unfavorable"
        score = 2

    return MacroSignal(name="Fed Funds Rate", value=round(rate, 2), trend=trend, score=score)


def score_cpi(yoy_cpi: float | None) -> MacroSignal:
    """Score CPI trend. Falling inflation = favorable for equities."""
    if yoy_cpi is None:
        return MacroSignal(name="CPI YoY", value=None, trend="neutral", score=5)

    if yoy_cpi <= 2.0:
        trend = "favorable"  # Low inflation, rate cuts possible
        score = 12
    elif yoy_cpi <= 3.5:
        trend = "neutral"
        score = 8
    elif yoy_cpi <= 5.0:
        trend = "unfavorable"
        score = 4
    else:
        trend = "unfavorable"
        score = 2

    return MacroSignal(name="CPI YoY", value=round(yoy_cpi, 2), trend=trend, score=score)


def get_macro_summary() -> MacroSummary:
    """Compute full macro signal summary."""
    yield_curve = score_yield_curve(get_yield_curve_spread())
    fed_funds = score_fed_funds(get_fed_funds_rate())
    cpi = score_cpi(get_cpi_trend())

    total = yield_curve.score + fed_funds.score + cpi.score
    # Cap at 15 (the weight in our scoring system)
    total = min(total, 15)

    return MacroSummary(
        yield_curve=yield_curve,
        fed_funds=fed_funds,
        cpi=cpi,
        total_score=total,
    )