import React, { useState, useEffect, useRef, useCallback } from 'react';
import { VIXGauge } from './components/VIXGauge';
import { MacroStrip } from './components/MacroStrip';
import { MacroChart } from './components/MacroChart';
import { ETFTable } from './components/ETFTable';
import { StockTable } from './components/StockTable';
import { ETFDetail } from './components/ETFDetail';
import { StockDetailView } from './components/StockDetail';
import { LoadingOverlay } from './components/LoadingOverlay';
import type { ScreenMode } from './types/api';
import {
  streamETFFast,
  streamETFFull,
  streamStocks,
} from './hooks/useApi';

import type { VIXRegime, MacroSummary, ETFScreenResult, StockScreenResult } from './types/api';

function App() {
  // ETF state
  const [etfResults, setEtfResults] = useState<ETFScreenResult[]>([]);
  const [vix, setVix] = useState<VIXRegime | null>(null);
  const [macro, setMacro] = useState<MacroSummary | null>(null);

  // Stock state
  const [stockResults, setStockResults] = useState<StockScreenResult[]>([]);

  // UI state
  const [activeTab, setActiveTab] = useState<'etfs' | 'stocks'>('etfs');
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [initialLoad, setInitialLoad] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ current: number; total: number } | null>(null);
  const [screenMode, setScreenMode] = useState<ScreenMode>('fast');

  const unsubRef = useRef<(() => void) | null>(null);

  const runETFScreen = useCallback((mode: 'fast' | 'full') => {
    // Cancel any ongoing stream
    unsubRef.current?.();
    unsubRef.current = null;

    setScreenMode(mode === 'fast' ? 'fast' : 'full');
    setLoading(true);
    setError(null);
    setEtfResults([]);
    setVix(null);
    setMacro(null);
    setProgress(null);

    const streamFn = mode === 'fast' ? streamETFFast : streamETFFull;
    let count = 0;

    const unsub = streamFn({
      onVix: (v) => setVix(v),
      onMacro: (m) => setMacro(m),
      onResult: (result) => {
        count++;
        setEtfResults(prev => [...prev, result]);
        setProgress({ current: count, total: 0 }); // total unknown until complete
      },
      onComplete: () => {
        setProgress(null);
        setLoading(false);
        setInitialLoad(false);
        // Sort by conviction score
        setEtfResults(prev => [...prev].sort((a, b) => b.conviction_score - a.conviction_score));
      },
      onError: (err) => {
        setError(err.message);
        setLoading(false);
        setInitialLoad(false);
      },
    });

    unsubRef.current = unsub;
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- intentional: trigger initial SSE data load
    runETFScreen('fast');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Cleanup SSE on unmount
  useEffect(() => {
    return () => {
      unsubRef.current?.();
    };
  }, []);

  const runStockScreen = useCallback(() => {
    // Cancel any ongoing stream
    unsubRef.current?.();
    unsubRef.current = null;

    setScreenMode('stocks');
    setLoading(true);
    setError(null);
    setStockResults([]);
    setVix(null);
    setMacro(null);
    setProgress(null);

    let count = 0;

    const unsub = streamStocks({
      onVix: (v) => setVix(v),
      onMacro: (m) => setMacro(m),
      onResult: (result) => {
        count++;
        setStockResults(prev => [...prev, result]);
        setProgress({ current: count, total: 0 });
      },
      onComplete: () => {
        setProgress(null);
        setLoading(false);
        // Sort by conviction score
        setStockResults(prev => [...prev].sort((a, b) => b.conviction_score - a.conviction_score));
      },
      onError: (err) => {
        setError(err.message);
        setLoading(false);
      },
    });

    unsubRef.current = unsub;
  }, []);

  const handleSelectSymbol = (symbol: string) => {
    setSelectedSymbol(symbol);
  };

  // Determine which detail view to show
  const isStock = activeTab === 'stocks' ||
    stockResults.some(s => s.symbol === selectedSymbol);

  if (selectedSymbol) {
    if (isStock) {
      return (
        <div className="app">
          <StockDetailView symbol={selectedSymbol} onBack={() => setSelectedSymbol(null)} />
        </div>
      );
    }
    return (
      <div className="app">
        <ETFDetail symbol={selectedSymbol} onBack={() => setSelectedSymbol(null)} />
      </div>
    );
  }



  // Show full-page loading overlay only on initial load
  if (initialLoad && loading && !vix && !macro && etfResults.length === 0) {
    return (
      <div className="app">
        <LoadingOverlay
          message="Loading market data..."
          submessage="Fetching VIX, macro signals, and screening ETFs"
        />
      </div>
    );
  }

  return (
    <div className="app">
      <header className="app__header">
        <h1>📉 Stock Screener</h1>
        <p className="app__subtitle">Top-down: VIX → Macro → Valuation → Fundamentals → Technicals</p>
      </header>

      {/* VIX Gauge */}
      <section className="app__vix">
        <VIXGauge vix={vix} loading={loading && !vix} />
      </section>

      {/* Macro Strip */}
      <section className="app__macro">
        <MacroStrip macro={macro} loading={loading && !macro} />
        <MacroChart macro={macro} />
      </section>

      {/* Tab + Controls */}
      <section className="app__controls">
        <div className="app__tabs">
          <button
            className={`btn btn--tab ${activeTab === 'etfs' ? 'btn--tab-active' : ''}`}
            onClick={() => setActiveTab('etfs')}
            disabled={loading}
          >
            ETFs {etfResults.length > 0 ? `(${etfResults.length})` : ''}
          </button>
          <button
            className={`btn btn--tab ${activeTab === 'stocks' ? 'btn--tab-active' : ''}`}
            onClick={() => {
              setActiveTab('stocks');
              if (stockResults.length === 0) runStockScreen();
            }}
            disabled={loading}
          >
            Stocks {stockResults.length > 0 ? `(${stockResults.length})` : ''}
          </button>
        </div>

        {activeTab === 'etfs' && (
          <div className="app__buttons">
            <button
              className="btn btn--primary"
              onClick={() => runETFScreen('fast')}
              disabled={loading}
            >
              {loading && screenMode === 'fast' ? `Screening... ${etfResults.length} loaded` : '🚀 Quick Screen'}
            </button>
            <button
              className="btn btn--secondary"
              onClick={() => runETFScreen('full')}
              disabled={loading}
            >
              {loading && screenMode === 'full' ? `Screening... ${etfResults.length} loaded` : '📊 Full Screen (with P/E & Technicals)'}
            </button>
          </div>
        )}

        {activeTab === 'stocks' && (
          <div className="app__buttons">
            <button
              className="btn btn--primary"
              onClick={runStockScreen}
              disabled={loading}
            >
              {loading && screenMode === 'stocks' ? `Screening... ${stockResults.length} loaded` : '🔬 Screen Stocks'}
            </button>
          </div>
        )}
      </section>

      {/* Loading progress bar */}
      {loading && progress && (etfResults.length > 0 || stockResults.length > 0) && (
        <section className="app__progress">
          <div className="progress-bar">
            <div
              className="progress-bar__fill"
              style={{ width: `${Math.min(progress.current / Math.max(progress.total || progress.current, 1) * 100, 100)}%` }}
            />
          </div>
          <span className="progress-bar__text">
            Streaming results... {progress.current} loaded
          </span>
        </section>
      )}

      {/* Error */}
      {error && (
        <div className="app__error">
          ❌ {error}
          <br />
          <small>Make sure the backend is running on port 8000 and API keys are set.</small>
        </div>
      )}

      {/* Results */}
      <section className="app__results">
        {activeTab === 'etfs' ? (
          <ETFTable
            results={etfResults}
            loading={loading && etfResults.length === 0}
            onSelectETF={handleSelectSymbol}
          />
        ) : (
          <StockTable
            results={stockResults}
            loading={loading && stockResults.length === 0}
            onSelectStock={handleSelectSymbol}
          />
        )}
      </section>

      {/* Metric glossary */}
      <section className="app__glossary">
        <details>
          <summary>📊 How to read this data</summary>
          <div className="glossary-content">
            <p><strong>Conviction Score (0-100)</strong> — Weighted combination of VIX regime, macro signals, P/E valuation, fundamentals, and technicals. Higher = more attractive entry point.</p>
            <p><strong>VIX Regime</strong> — CBOE Volatility Index. &lt;15 = Calm (low fear, may be overbought), 15-25 = Elevated, 25-35 = High, &gt;35 = Extreme (high fear, potential bottoms).</p>
            <p><strong>Macro Score</strong> — Yield curve, Fed Funds rate, and CPI trends. Higher = more favorable conditions for equities.</p>
            <p><strong>Val% (P/E Percentile)</strong> — Where the current P/E ratio sits in its 5-year range. 0% = cheapest P/E in 5 years, 100% = most expensive. For ETFs where P/E is unavailable, shows price percentile (rolling 1-year range) as a rough proxy — clearly labeled as such.</p>
            <p><strong>P/E Ratio</strong> — Trailing Price-to-Earnings. Lower = cheaper per unit of earnings. For ETFs, when direct P/E isn't reported, it's estimated from the weighted average P/E of top holdings (cumulative ~80% of portfolio weight), marked with 'est.'.</p>
            <p><strong>RSI (14-day)</strong> — Relative Strength Index. &lt;30 = oversold (potential buy), &gt;70 = overbought.</p>
            <p><strong>200 SMA</strong> — 200-day Simple Moving Average. Price below SMA = in a longer-term downtrend.</p>
            <p><strong>Debt/Equity</strong> — Leverage metric. &lt;0.5 = strong balance sheet, &gt;2 = heavily leveraged.</p>
            <p><strong>FCF Positive</strong> — Free Cash Flow &gt; 0. Companies generating cash after capital expenditures.</p>
            <p><strong>Profit Margin</strong> — Net Income / Revenue. &gt;15% = strong pricing power and efficiency.</p>
          </div>
        </details>
      </section>

      <footer className="app__footer">
        <small>
          Data: Yahoo Finance · FRED · Alpha Vantage | Educational tool, not financial advice
        </small>
      </footer>
    </div>
  );
}

export default App;