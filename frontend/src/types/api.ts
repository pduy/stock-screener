export interface VIXRegime {
  value: number;
  regime: string;
  score: number;
}

export interface MacroSignal {
  name: string;
  value: number | null;
  trend: string;
  score: number;
}

export interface MacroSummary {
  yield_curve: MacroSignal;
  fed_funds: MacroSignal;
  cpi: MacroSignal;
  total_score: number;
}

export interface ETPEResult {
  symbol: string;
  name: string;
  type: string;
  current_pe: number | null;
  pe_percentile: number | null;
  forward_pe: number | null;
  price: number | null;
  pe_estimated?: boolean;
  description?: string | null;
}

export interface TechnicalSignals {
  rsi: number | null;
  rsi_oversold: boolean;
  below_200sma: boolean;
  volume_spike: boolean;
  score: number;
}

export interface Fundamentals {
  debt_equity: number | null;
  fcf_positive: boolean | null;
  earnings_surprise: number[];
  profit_margin: number | null;
  score: number;
}

export interface ETFScreenResult {
  symbol: string;
  name: string;
  type: string;
  description?: string | null;
  vix_regime: VIXRegime;
  macro_score: number;
  pe_result: ETPEResult;
  technicals: TechnicalSignals | null;
  conviction_score: number;
  price: number | null;
}

export interface ScreenResponse {
  results: ETFScreenResult[];
  vix: VIXRegime;
  macro: MacroSummary;
}

export interface StockDetail {
  symbol: string;
  name: string;
  sector: string | null;
  description: string | null;
  fundamentals: Fundamentals | null;
  technicals: TechnicalSignals | null;
}

export interface StockScreenResult {
  symbol: string;
  name: string;
  sector: string | null;
  description?: string | null;
  price: number | null;
  pe_result: ETPEResult | null;
  fundamentals: Fundamentals | null;
  technicals: TechnicalSignals | null;
  conviction_score: number;
}

export interface StockScreenResponse {
  results: StockScreenResult[];
  vix: VIXRegime;
  macro: MacroSummary;
}

export interface PEHistoryPoint {
  date: string;
  price: number;
  pe: number | null;
  percentile: number;
  data_source: 'pe' | 'price';
}

export type ScreenMode = 'fast' | 'full' | 'stocks';

// SSE event types
export interface SSEEvent {
  type: 'vix' | 'macro' | 'result' | 'complete';
  data: VIXRegime | MacroSummary | ETFScreenResult | StockScreenResult | { total: number } | null;
}