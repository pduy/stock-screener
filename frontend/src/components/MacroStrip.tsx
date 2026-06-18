import React from 'react';
import type { MacroSummary, MacroSignal } from '../types/api';

interface Props {
  macro: MacroSummary | null;
  loading: boolean;
}

const trendIcons: Record<string, string> = {
  favorable: '🟢',
  neutral: '🟡',
  unfavorable: '🔴',
};

const SignalCard: React.FC<{ signal: MacroSignal }> = ({ signal }) => (
  <div className="macro-signal">
    <span className="macro-signal__icon">{trendIcons[signal.trend] || '⚪'}</span>
    <div className="macro-signal__content">
      <div className="macro-signal__name">{signal.name}</div>
      <div className="macro-signal__value">
        {signal.value !== null ? signal.value : 'N/A'}
      </div>
    </div>
    <div className="macro-signal__score">+{signal.score}</div>
  </div>
);

export const MacroStrip: React.FC<Props> = ({ macro, loading }) => {
  if (loading || !macro) {
    return <div className="macro-strip macro-strip--loading">Loading macro signals...</div>;
  }

  return (
    <div className="macro-strip">
      <SignalCard signal={macro.yield_curve} />
      <SignalCard signal={macro.fed_funds} />
      <SignalCard signal={macro.cpi} />
      <div className="macro-strip__total">
        Macro Score: {macro.total_score}/15
      </div>
    </div>
  );
};