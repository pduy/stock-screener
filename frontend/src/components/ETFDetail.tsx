import React, { useState, useEffect } from 'react';
import { fetchStockDetail, fetchETFHoldings } from '../hooks/useApi';
import { PEChart } from './PEChart';
import type { StockDetail, TechnicalSignals, Fundamentals } from '../types/api';

interface Props {
  symbol: string;
  onBack: () => void;
}

const SignalBadge: React.FC<{ label: string; active: boolean; detail?: string }> = ({
  label,
  active,
  detail,
}) => (
  <span className={`signal-badge ${active ? 'signal-badge--active' : 'signal-badge--inactive'}`}>
    {label} {detail && `(${detail})`}
  </span>
);

const FundamentalsCard: React.FC<{ fundamentals: Fundamentals }> = ({ fundamentals }) => (
  <div className="detail-card">
    <h4>Fundamentals (Score: {fundamentals.score}/15)</h4>
    <div className="detail-grid">
      <div>
        <span className="detail-label">Debt/Equity:</span>{' '}
        <span className="detail-tooltip" title="Lower is better. D/E < 0.5 = strong balance sheet">
          {fundamentals.debt_equity !== null ? fundamentals.debt_equity.toFixed(2) : 'N/A'} ℹ️
        </span>
      </div>
      <div>
        <span className="detail-label">FCF Positive:</span>{' '}
        <span className="detail-tooltip" title="Free Cash Flow positive means the company generates cash after capital expenditures">
          {fundamentals.fcf_positive !== null ? (fundamentals.fcf_positive ? '✅ Yes' : '❌ No') : 'N/A'} ℹ️
        </span>
      </div>
      <div>
        <span className="detail-label">Profit Margin:</span>{' '}
        <span className="detail-tooltip" title="Net income / Revenue. >15% is strong, >5% is decent">
          {fundamentals.profit_margin !== null
            ? `${(fundamentals.profit_margin * 100).toFixed(1)}%`
            : 'N/A'} ℹ️
        </span>
      </div>
      <div>
        <span className="detail-label">Earnings Surprise:</span>{' '}
        {fundamentals.earnings_surprise.length > 0
          ? fundamentals.earnings_surprise.map((s, i) => (
              <span key={i} className={s > 0 ? 'positive' : 'negative'}>
                {s > 0 ? '+' : ''}{s.toFixed(1)}%{' '}
              </span>
            ))
          : 'N/A'}
      </div>
    </div>
  </div>
);

const TechnicalsCard: React.FC<{ technicals: TechnicalSignals }> = ({ technicals }) => (
  <div className="detail-card">
    <h4>Technicals (Score: {technicals.score}/15)</h4>
    <div className="detail-grid">
      <SignalBadge label="RSI Oversold" active={technicals.rsi_oversold} detail={technicals.rsi?.toFixed(0)} />
      <SignalBadge label="Below 200 SMA" active={technicals.below_200sma} />
      <SignalBadge label="Volume Spike" active={technicals.volume_spike} />
    </div>
    <p className="detail-explanation">
      <strong>RSI &lt; 30</strong> = oversold (potential buying opportunity).{' '}
      <strong>Below 200 SMA</strong> = in a downtrend (contrarian signal).{' '}
      <strong>Volume Spike</strong> + green day = institutional buying.
    </p>
  </div>
);

export const ETFDetail: React.FC<Props> = ({ symbol, onBack }) => {
  const [detail, setDetail] = useState<StockDetail | null>(null);
  const [holdings, setHoldings] = useState<StockDetail[]>([]);
  const [loading, setLoading] = useState(true);
  const [holdingsLoading, setHoldingsLoading] = useState(false);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLoading(true);
    fetchStockDetail(symbol)
      .then(setDetail)
      .finally(() => setLoading(false));
  }, [symbol]);

  const loadHoldings = () => {
    setHoldingsLoading(true);
    fetchETFHoldings(symbol)
      .then(setHoldings)
      .finally(() => setHoldingsLoading(false));
  };

  if (loading || !detail) {
    return (
      <div className="etf-detail">
        <button className="btn-back" onClick={onBack}>← Back</button>
        <p>Loading {symbol}...</p>
      </div>
    );
  }

  return (
    <div className="etf-detail">
      <div className="etf-detail__header">
        <button className="btn-back" onClick={onBack}>← Back</button>
        <h2>
          {detail.symbol} — {detail.name}
        </h2>
        {detail.sector && <span className="etf-type">{detail.sector}</span>}
      </div>

      {detail.description && (
        <div className="detail-card detail-description">
          <p>{detail.description}</p>
        </div>
      )}

      <PEChart symbol={detail.symbol} />

      {detail.fundamentals && <FundamentalsCard fundamentals={detail.fundamentals} />}
      {detail.technicals && <TechnicalsCard technicals={detail.technicals} />}

      <div className="etf-detail__holdings">
        <button className="btn-primary" onClick={loadHoldings} disabled={holdingsLoading}>
          {holdingsLoading ? 'Loading Holdings...' : 'Show Top Holdings'}
        </button>

        {holdings.length > 0 && (
          <table className="etf-table etf-table--compact">
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Name</th>
                <th>Sector</th>
                <th>Fund. Score</th>
                <th>Tech. Score</th>
              </tr>
            </thead>
            <tbody>
              {holdings.map((h) => (
                <tr key={h.symbol}>
                  <td>{h.symbol}</td>
                  <td>{h.name}</td>
                  <td>{h.sector || '—'}</td>
                  <td>{h.fundamentals?.score ?? '—'}/15</td>
                  <td>{h.technicals?.score ?? '—'}/15</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};