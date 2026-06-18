"""Pydantic response models."""

from pydantic import BaseModel


class VIXRegime(BaseModel):
    value: float
    regime: str  # calm, elevated, high, extreme
    score: int  # 0-30


class MacroSignal(BaseModel):
    name: str
    value: float | None
    trend: str  # favorable, neutral, unfavorable
    score: int  # 0-15 combined


class MacroSummary(BaseModel):
    yield_curve: MacroSignal
    fed_funds: MacroSignal
    cpi: MacroSignal
    total_score: int


class ETPEResult(BaseModel):
    symbol: str
    name: str
    type: str
    current_pe: float | None
    pe_percentile: float | None  # 0-100, position in 5yr range; 0=cheapest, 100=most expensive
    forward_pe: float | None
    price: float | None
    pe_estimated: bool = False  # True if P/E was estimated from holdings rather than directly reported
    description: str | None = None


class TechnicalSignals(BaseModel):
    rsi: float | None
    rsi_oversold: bool
    below_200sma: bool
    volume_spike: bool
    score: int  # 0-15


class Fundamentals(BaseModel):
    debt_equity: float | None
    fcf_positive: bool | None
    earnings_surprise: list[float]  # last N quarters, as percentage
    profit_margin: float | None
    score: int  # 0-15


class StockDetail(BaseModel):
    symbol: str
    name: str
    sector: str | None
    description: str | None = None
    fundamentals: Fundamentals | None
    technicals: TechnicalSignals | None


class ETFScreenResult(BaseModel):
    symbol: str
    name: str
    type: str
    description: str | None = None
    vix_regime: VIXRegime
    macro_score: int
    pe_result: ETPEResult
    technicals: TechnicalSignals | None
    conviction_score: int  # 0-100
    price: float | None


class StockScreenResult(BaseModel):
    symbol: str
    name: str
    sector: str | None
    description: str | None = None
    price: float | None
    pe_result: ETPEResult | None = None
    fundamentals: Fundamentals | None = None
    technicals: TechnicalSignals | None = None
    conviction_score: int  # 0-100


class PEHistoryPoint(BaseModel):
    date: str
    price: float
    pe: float | None = None  # Estimated P/E ratio at this point (None if unavailable, e.g. ETFs)
    percentile: float  # 0-100: where P/E (or price) sits in historical range; 0=cheapest, 100=most expensive
    data_source: str = "pe"  # "pe" = actual P/E based, "price" = price-percentile fallback (no P/E available)


class StockScreenResponse(BaseModel):
    results: list[StockScreenResult]
    vix: VIXRegime
    macro: MacroSummary


class ScreenResponse(BaseModel):
    results: list[ETFScreenResult]
    vix: VIXRegime
    macro: MacroSummary