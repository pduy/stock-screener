import React from 'react';
import type { MacroSummary } from '../types/api';

interface Props {
  macro: MacroSummary | null;
}

export const MacroChart: React.FC<Props> = ({ macro }) => {
  if (!macro) return null;

  return (
    <div className="macro-chart">
      <h3>Macro Context</h3>
      <div className="macro-chart__bars">
        <div className="macro-chart__bar">
          <div className="macro-chart__label">Yield Curve</div>
          <div className="macro-chart__track">
            <div
              className="macro-chart__fill"
              style={{
                width: `${(macro.yield_curve.score / 15) * 100}%`,
                backgroundColor: macro.yield_curve.trend === 'favorable' ? '#22c55e' : macro.yield_curve.trend === 'neutral' ? '#f59e0b' : '#ef4444',
              }}
            />
          </div>
          <div className="macro-chart__score">{macro.yield_curve.score}/15</div>
        </div>
        <div className="macro-chart__bar">
          <div className="macro-chart__label">Fed Funds</div>
          <div className="macro-chart__track">
            <div
              className="macro-chart__fill"
              style={{
                width: `${(macro.fed_funds.score / 15) * 100}%`,
                backgroundColor: macro.fed_funds.trend === 'favorable' ? '#22c55e' : macro.fed_funds.trend === 'neutral' ? '#f59e0b' : '#ef4444',
              }}
            />
          </div>
          <div className="macro-chart__score">{macro.fed_funds.score}/15</div>
        </div>
        <div className="macro-chart__bar">
          <div className="macro-chart__label">CPI</div>
          <div className="macro-chart__track">
            <div
              className="macro-chart__fill"
              style={{
                width: `${(macro.cpi.score / 15) * 100}%`,
                backgroundColor: macro.cpi.trend === 'favorable' ? '#22c55e' : macro.cpi.trend === 'neutral' ? '#f59e0b' : '#ef4444',
              }}
            />
          </div>
          <div className="macro-chart__score">{macro.cpi.score}/15</div>
        </div>
      </div>
      <div className="macro-chart__total">
        Total: {macro.total_score}/15
      </div>
    </div>
  );
};