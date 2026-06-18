import React from 'react';
import type { ETFScreenResult } from '../types/api';

interface Props {
  results: ETFScreenResult[];
  loading: boolean;
  onSelectETF: (symbol: string) => void;
}

const typeLabels: Record<string, string> = {
  sector: 'Sector',
  index: 'Index',
  thematic: 'Thematic',
  bond: 'Bond',
  commodity: 'Commodity',
  international: 'Intl',
};

const convictionColors = (score: number): string => {
  if (score >= 70) return '#22c55e';
  if (score >= 50) return '#f59e0b';
  if (score >= 30) return '#f97316';
  return '#6b7280';
};

const Th: React.FC<{ title: string; tooltip: string; children?: React.ReactNode }> = ({ title, tooltip, children }) => (
  <th>
    <span className="th-tooltip" title={tooltip}>
      {title} <span className="th-info">ℹ️</span>
    </span>
    {children}
  </th>
);

export const ETFTable: React.FC<Props> = ({ results, loading, onSelectETF }) => {
  if (loading && results.length === 0) {
    return <div className="etf-table etf-table--loading">Screening ETFs…</div>;
  }

  if (results.length === 0) {
    return <div className="etf-table etf-table--empty">No ETFs found. Try running a screen.</div>;
  }

  return (
    <div className="etf-table-wrapper">
      <table className="etf-table">
        <thead>
          <tr>
            <Th title="Conviction" tooltip="Combined score (0-100) from VIX, Macro, P/E, Fundamentals, and Technicals">
              Conviction
            </Th>
            <Th title="Symbol" tooltip="Ticker symbol — click to see details and historical valuation">
              Symbol
            </Th>
            <Th title="Name" tooltip="ETF name">
              Name
            </Th>
            <Th title="Type" tooltip="Category: Sector, Index, Thematic, Bond, Commodity, or International">
              Type
            </Th>
            <Th title="Price" tooltip="Latest traded price">
              Price
            </Th>
            <Th title="P/E" tooltip="Trailing Price-to-Earnings ratio. Lower = cheaper. For ETFs, estimated from top holdings when direct P/E unavailable. Marked 'est.' when estimated.">
              P/E
            </Th>
            <Th title="Val%" tooltip="Where the current P/E (or price, if P/E unavailable) sits in its 5-year historical range. 0% = cheapest ever, 100% = most expensive ever. Based on actual P/E percentile when available.">
              Val%
            </Th>
            <Th title="RSI" tooltip="Relative Strength Index (14-day). &lt;30 = oversold, &gt;70 = overbought">
              RSI
            </Th>
            <Th title="200 SMA" tooltip="Is price below the 200-day Simple Moving Average? Below = downtrend.">
              200 SMA
            </Th>
            <Th title="Vol Spike" tooltip="Recent volume significantly above average — may indicate institutional activity">
              Vol ⚡
            </Th>
          </tr>
        </thead>
        <tbody>
          {results.map((etf) => (
            <tr
              key={etf.symbol}
              className="etf-table__row etf-table__row--clickable"
              onClick={() => onSelectETF(etf.symbol)}
              title={etf.description || undefined}
            >
              <td>
                <span
                  className="conviction-badge"
                  style={{ backgroundColor: convictionColors(etf.conviction_score) }}
                >
                  {etf.conviction_score}
                </span>
              </td>
              <td className="etf-table__symbol">{etf.symbol}</td>
              <td className="etf-table__name">{etf.name}</td>
              <td>
                <span className={`etf-type etf-type--${etf.type}`}>
                  {typeLabels[etf.type] || etf.type}
                </span>
              </td>
              <td>{etf.price?.toFixed(2) ?? '—'}</td>
              <td>{etf.pe_result.current_pe?.toFixed(1) ?? '—'}{etf.pe_result.pe_estimated ? ' est.' : ''}</td>
              <td>
                {etf.pe_result.pe_percentile !== null && etf.pe_result.pe_percentile !== undefined ? (
                  <span style={{
                    color: etf.pe_result.pe_percentile <= 25 ? '#22c55e'
                      : etf.pe_result.pe_percentile <= 50 ? '#f59e0b'
                      : etf.pe_result.pe_percentile <= 75 ? '#f97316'
                      : '#ef4444',
                    fontWeight: 600,
                  }}>
                    {etf.pe_result.pe_percentile.toFixed(0)}%
                  </span>
                ) : '—'}
              </td>
              <td>{etf.technicals?.rsi?.toFixed(0) ?? '—'}</td>
              <td>{etf.technicals?.below_200sma ? 'Below' : 'Above'}</td>
              <td>{etf.technicals?.volume_spike ? '⚡' : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};