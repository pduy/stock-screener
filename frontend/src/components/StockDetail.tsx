import React, { useState, useEffect } from 'react';
import { fetchStockDetail } from '../hooks/useApi';
import { PEChart } from './PEChart';
import type { StockDetail as StockDetailType, TechnicalSignals, Fundamentals } from '../types/api';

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
        <span className="detail-tooltip" title="Lower is better. D/E &lt; 0.5 = strong balance sheet">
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
        <span className="detail-tooltip" title="Net income / Revenue. &gt;15% is strong, &gt;5% is decent">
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

export const StockDetailView: React.FC<Props> = ({ symbol, onBack }) => {
  const [detail, setDetail] = useState<StockDetailType | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- intentional: fetch data on mount
    setLoading(true);
    fetchStockDetail(symbol)
      .then(setDetail)
      .finally(() => setLoading(false));
  }, [symbol]);

  if (loading || !detail) {
    return (
      <div className="etf-detail">
        <button className="btn-back" onClick={onBack}>← Back</button>
        <LoadingContent symbol={symbol} />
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
        {detail.sector && <span className="etf-type etf-type--sector">{detail.sector}</span>}
      </div>

      {detail.description && (
        <div className="detail-card detail-description">
          <p>{detail.description}</p>
        </div>
      )}

      <PEChart
        symbol={detail.symbol}
      />

      {detail.fundamentals && <FundamentalsCard fundamentals={detail.fundamentals} />}
      {detail.technicals && <TechnicalsCard technicals={detail.technicals} />}
    </div>
  );
};

const LoadingContent: React.FC<{ symbol: string }> = ({ symbol }) => (
  <div className="loading-inline">
    <div className="spinner"><div className="spinner__ring" /></div>
    <p>Loading {symbol} details...</p>
  </div>
);