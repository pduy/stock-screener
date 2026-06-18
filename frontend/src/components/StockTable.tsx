import React from 'react';
import type { StockScreenResult } from '../types/api';

interface Props {
  results: StockScreenResult[];
  loading: boolean;
  onSelectStock: (symbol: string) => void;
}

const sectorColors: Record<string, string> = {
  Technology: '#60a5fa',
  Financial: '#a78bfa',
  Healthcare: '#34d399',
  'Consumer Staples': '#fbbf24',
  'Consumer Discretionary': '#f97316',
  Industrial: '#94a3b8',
  Energy: '#ef4444',
  Communication: '#f472b6',
};

const convictionColors = (score: number): string => {
  if (score >= 70) return '#22c55e';
  if (score >= 50) return '#f59e0b';
  if (score >= 30) return '#f97316';
  return '#6b7280';
};

const Th: React.FC<{ title: string; tooltip: string }> = ({ title, tooltip }) => (
  <th>
    <span className="th-tooltip" title={tooltip}>
      {title} <span className="th-info">ℹ️</span>
    </span>
  </th>
);

export const StockTable: React.FC<Props> = ({ results, loading, onSelectStock }) => {
  if (loading && results.length === 0) {
    return <div className="etf-table etf-table--loading">Screening stocks…</div>;
  }

  if (results.length === 0) {
    return <div className="etf-table etf-table--empty">No stocks found. Click "Screen Stocks" to start.</div>;
  }

  return (
    <div className="etf-table-wrapper">
      <table className="etf-table">
        <thead>
          <tr>
            <Th title="Conviction" tooltip="Combined score (0-100) from VIX, Macro, P/E, Fundamentals, and Technicals" />
            <Th title="Symbol" tooltip="Ticker symbol — click to see details and historical valuation" />
            <Th title="Name" tooltip="Company name" />
            <Th title="Sector" tooltip="Industry sector classification" />
            <Th title="Price" tooltip="Latest traded price" />
            <Th title="P/E" tooltip="Trailing Price-to-Earnings ratio. Lower = cheaper per unit of earnings. Marked 'est.' when estimated from sector averages." />
            <Th title="Val%" tooltip="Where the current P/E (or price, if P/E unavailable) sits in its 5-year historical range. 0% = cheapest ever, 100% = most expensive ever. Based on actual P/E percentile when available." />
            <Th title="RSI" tooltip="Relative Strength Index (14-day). <30 = oversold, >70 = overbought." />
            <Th title="D/E" tooltip="Debt-to-Equity ratio. Lower is better. <0.5 is strong." />
            <Th title="FCF+" tooltip="Is Free Cash Flow positive? Positive means the company generates cash." />
            <Th title="Margin" tooltip="Profit margin (Net Income / Revenue). >15% is strong." />
          </tr>
        </thead>
        <tbody>
          {results.map((stock) => (
            <tr
              key={stock.symbol}
              className="etf-table__row etf-table__row--clickable"
              onClick={() => onSelectStock(stock.symbol)}
              title={stock.description || undefined}
            >
              <td>
                <span
                  className="conviction-badge"
                  style={{ backgroundColor: convictionColors(stock.conviction_score) }}
                >
                  {stock.conviction_score}
                </span>
              </td>
              <td className="etf-table__symbol">{stock.symbol}</td>
              <td className="etf-table__name">{stock.name}</td>
              <td>
                <span
                  className="etf-type"
                  style={{ color: sectorColors[stock.sector ?? ''] ?? '#9ca3af' }}
                >
                  {stock.sector ?? '—'}
                </span>
              </td>
              <td>{stock.price?.toFixed(2) ?? '—'}</td>
              <td>{stock.pe_result?.current_pe?.toFixed(1) ?? '—'}{stock.pe_result?.pe_estimated ? ' est.' : ''}</td>
              <td>
                {stock.pe_result?.pe_percentile !== undefined && stock.pe_result?.pe_percentile !== null ? (
                  <span style={{
                    color: stock.pe_result.pe_percentile <= 25 ? '#22c55e'
                      : stock.pe_result.pe_percentile <= 50 ? '#f59e0b'
                      : stock.pe_result.pe_percentile <= 75 ? '#f97316'
                      : '#ef4444',
                    fontWeight: 600,
                  }}>
                    {stock.pe_result.pe_percentile.toFixed(0)}%
                  </span>
                ) : '—'}
              </td>
              <td>{stock.technicals?.rsi?.toFixed(0) ?? '—'}</td>
              <td>{stock.fundamentals?.debt_equity !== null && stock.fundamentals?.debt_equity !== undefined ? stock.fundamentals.debt_equity.toFixed(2) : '—'}</td>
              <td>{stock.fundamentals?.fcf_positive === true ? '✅' : stock.fundamentals?.fcf_positive === false ? '❌' : '—'}</td>
              <td>{stock.fundamentals?.profit_margin !== null && stock.fundamentals?.profit_margin !== undefined ? `${(stock.fundamentals.profit_margin * 100).toFixed(1)}%` : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};