import React from 'react';
import type { VIXRegime } from '../types/api';

interface Props {
  vix: VIXRegime | null;
  loading: boolean;
}

const regimeColors: Record<string, { bg: string; text: string; label: string }> = {
  calm: { bg: '#22c55e', text: '#fff', label: 'Calm' },
  elevated: { bg: '#f59e0b', text: '#fff', label: 'Elevated' },
  high: { bg: '#ef4444', text: '#fff', label: 'High' },
  extreme: { bg: '#7c2d12', text: '#fff', label: 'EXTREME' },
  unknown: { bg: '#6b7280', text: '#fff', label: '—' },
};

export const VIXGauge: React.FC<Props> = ({ vix, loading }) => {
  if (loading || !vix) {
    return (
      <div className="vix-gauge vix-gauge--loading">
        <div className="vix-gauge__value">···</div>
        <div className="vix-gauge__label">Loading VIX data...</div>
      </div>
    );
  }

  const style = regimeColors[vix.regime] || regimeColors.unknown;

  return (
    <div
      className="vix-gauge"
      style={{ backgroundColor: style.bg, color: style.text }}
    >
      <div className="vix-gauge__value">{vix.value.toFixed(1)}</div>
      <div className="vix-gauge__label">VIX · {style.label}</div>
      <div className="vix-gauge__score">Conviction: +{vix.score}/30</div>
    </div>
  );
};