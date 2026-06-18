"""Conviction score calculation — combines all signal layers."""

from app.models import VIXRegime, MacroSummary, ETPEResult, TechnicalSignals
from app.config import load_config


def calculate_conviction(
    vix: VIXRegime | None,
    macro: MacroSummary | None,
    pe: ETPEResult,
    technicals: TechnicalSignals | None,
    fundamentals_score: int | None = None,  # Only for stocks
) -> int:
    """Calculate weighted conviction score (0-100)."""
    cfg = load_config()["scoring"]

    vix_score = vix.score if vix else 0
    macro_score = macro.total_score if macro else 0
    pe_score = score_pe_from_result(pe)

    tech_score = technicals.score if technicals else 0
    fund_score = fundamentals_score if fundamentals_score else 0

    # Weighted sum
    total = (
        vix_score * (cfg["vix"] / 30)  # Normalize: max vix score is 30
        + macro_score  # Already capped at 15
        + pe_score * (cfg["pe_percentile"] / 25)  # Normalize: max pe_score is 25
        + fund_score  # Already capped at 15
        + tech_score  # Already capped at 15
    )

    return min(int(total), 100)


def score_pe_from_result(pe: ETPEResult) -> int:
    """Re-score P/E percentile for conviction calculation."""
    if pe.pe_percentile is None:
        return 0

    if pe.pe_percentile <= 6.25:
        return 25
    elif pe.pe_percentile <= 12.5:
        return 20
    elif pe.pe_percentile <= 25:
        return 15
    elif pe.pe_percentile <= 50:
        return 8
    elif pe.pe_percentile <= 75:
        return 4
    else:
        return 0