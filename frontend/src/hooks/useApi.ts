import type { ScreenResponse, VIXRegime, MacroSummary, StockDetail, StockScreenResponse, PEHistoryPoint } from '../types/api';

const API_BASE = "/api";

export async function fetchScreen(mode: 'fast' | 'full'): Promise<ScreenResponse> {
  const endpoint = mode === "fast" ? "/etfs/screen/fast" : "/etfs/screen";
  const res = await fetch(`${API_BASE}${endpoint}`);
  if (!res.ok) throw new Error(`Failed to fetch screen data: ${res.statusText}`);
  return res.json() as Promise<ScreenResponse>;
}

export async function fetchStocks(): Promise<StockScreenResponse> {
  const res = await fetch(`${API_BASE}/stocks/screen`);
  if (!res.ok) throw new Error(`Failed to fetch stocks: ${res.statusText}`);
  return res.json() as Promise<StockScreenResponse>;
}

export async function fetchVIX(): Promise<VIXRegime> {
  const res = await fetch(`${API_BASE}/macro/vix`);
  if (!res.ok) throw new Error(`Failed to fetch VIX: ${res.statusText}`);
  return res.json() as Promise<VIXRegime>;
}

export async function fetchMacro(): Promise<MacroSummary> {
  const res = await fetch(`${API_BASE}/macro/summary`);
  if (!res.ok) throw new Error(`Failed to fetch macro: ${res.statusText}`);
  return res.json() as Promise<MacroSummary>;
}

export async function fetchStockDetail(symbol: string): Promise<StockDetail> {
  const res = await fetch(`${API_BASE}/stocks/detail/${symbol}`);
  if (!res.ok) throw new Error(`Failed to fetch stock detail: ${res.statusText}`);
  return res.json() as Promise<StockDetail>;
}

export async function fetchETFDetail(symbol: string): Promise<StockDetail> {
  const res = await fetch(`${API_BASE}/stocks/detail/${symbol}`);
  if (!res.ok) throw new Error(`Failed to fetch ETF detail: ${res.statusText}`);
  return res.json() as Promise<StockDetail>;
}

export async function fetchETFHoldings(etfSymbol: string): Promise<StockDetail[]> {
  const res = await fetch(`${API_BASE}/stocks/etf-holdings/${etfSymbol}`);
  if (!res.ok) throw new Error(`Failed to fetch ETF holdings: ${res.statusText}`);
  return res.json() as Promise<StockDetail[]>;
}

export async function fetchPEHistory(symbol: string): Promise<PEHistoryPoint[]> {
  const res = await fetch(`${API_BASE}/etfs/pe-history/${symbol}`);
  if (!res.ok) throw new Error(`Failed to fetch PE history: ${res.statusText}`);
  return res.json() as Promise<PEHistoryPoint[]>;
}

export async function fetchStockPEHistory(symbol: string): Promise<PEHistoryPoint[]> {
  const res = await fetch(`${API_BASE}/stocks/pe-history/${symbol}`);
  if (!res.ok) throw new Error(`Failed to fetch stock PE history: ${res.statusText}`);
  return res.json() as Promise<PEHistoryPoint[]>;
}

// SSE streaming for progressive results
export type SSEEventType = 'vix' | 'macro' | 'result' | 'complete';

export interface SSECallbacks<T> {
  onVix?: (vix: VIXRegime) => void;
  onMacro?: (macro: MacroSummary) => void;
  onResult?: (result: T) => void;
  onComplete?: (total: number) => void;
  onError?: (error: Error) => void;
}

export function streamETFFast(callbacks: SSECallbacks<import('../types/api').ETFScreenResult>): () => void {
  return streamSSE("/etfs/screen/fast/stream", callbacks);
}

export function streamETFFull(callbacks: SSECallbacks<import('../types/api').ETFScreenResult>): () => void {
  return streamSSE("/etfs/screen/stream", callbacks);
}

export function streamStocks(callbacks: SSECallbacks<import('../types/api').StockScreenResult>): () => void {
  return streamSSE("/stocks/screen/stream", callbacks);
}

function streamSSE<T>(endpoint: string, callbacks: SSECallbacks<T>): () => void {
  const url = `${API_BASE}${endpoint}`;
  const eventSource = new EventSource(url);

  eventSource.onmessage = (event) => {
    try {
      const parsed = JSON.parse(event.data);
      const type: SSEEventType = parsed.type;
      const data = parsed.data;

      switch (type) {
        case 'vix':
          callbacks.onVix?.(data);
          break;
        case 'macro':
          callbacks.onMacro?.(data);
          break;
        case 'result':
          callbacks.onResult?.(data as T);
          break;
        case 'complete':
          callbacks.onComplete?.(data?.total ?? 0);
          eventSource.close();
          break;
      }
    } catch {
      // Ignore parse errors for keep-alive messages
    }
  };

  eventSource.onerror = () => {
    callbacks.onError?.(new Error('SSE connection error'));
    eventSource.close();
  };

  // Return unsubscribe function
  return () => {
    eventSource.close();
  };
}