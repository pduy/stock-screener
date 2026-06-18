import React, { useState, useEffect } from 'react';
import {
  ComposedChart, Area, Line, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, ReferenceLine,
} from 'recharts';
import { fetchPEHistory } from '../hooks/useApi';
import type { PEHistoryPoint } from '../types/api';

interface Props {
  symbol: string;
  currentPE?: number | null;
  pePercentile?: number | null;
  peEstimated?: boolean;
}

const CustomTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ value: number; name: string; color: string }>;
  label?: string;
  dataSource?: string;
}> = ({ active, payload, label, dataSource }) => {
  if (!active || !payload || payload.length === 0) return null;

  const isPeBased = dataSource === 'pe';

  return (
    <div className="pe-chart__tooltip">
      <p className="pe-chart__tooltip-date">{label}</p>
      {payload.map((p, i) => (
        <p key={i} style={{ color: p.color }}>
          <strong>{p.name}:</strong>{' '}
          {p.name === 'Price' ? `$${p.value.toFixed(2)}`
            : p.name === 'P/E'
              ? p.value.toFixed(1)
              : `${p.value.toFixed(1)}%`}
        </p>
      ))}
      {(() => {
        const percEntry = payload.find(p => p.name === 'Valuation' || p.name === 'P/E Percentile');
        if (percEntry) {
          const val = percEntry.value;
          let label = 'Expensive';
          let color = '#ef4444';
          if (val <= 25) { label = '🟢 Cheap'; color = '#22c55e'; }
          else if (val <= 50) { label = '🟡 Fair Value'; color = '#f59e0b'; }
          else if (val <= 75) { label = '🟠 Above Avg'; color = '#f97316'; }
          return <p style={{ color }}>Zone: {label}</p>;
        }
        return null;
      })()}
      <p className="pe-chart__tooltip-source">
        {isPeBased ? 'Based on P/E ratio' : '⚠️ Based on price percentile (P/E unavailable)'}
      </p>
    </div>
  );
};

export const PEChart: React.FC<Props> = ({ symbol, currentPE, pePercentile, peEstimated }) => {
  const [data, setData] = useState<PEHistoryPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- intentional: fetch data on mount
    setLoading(true);
    setError(null);
    fetchPEHistory(symbol)
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false));
  }, [symbol]);

  if (loading) {
    return (
      <div className="pe-chart pe-chart--loading">
        <h4>Valuation History (5Y)</h4>
        <p>Loading historical data…</p>
      </div>
    );
  }

  if (error || data.length === 0) {
    return (
      <div className="pe-chart pe-chart--error">
        <h4>Valuation History (5Y)</h4>
        <p>Historical data unavailable for {symbol}</p>
      </div>
    );
  }

  const isPeBased = data[0]?.data_source === 'pe';
  const hasPeData = data.some(d => d.pe !== null && d.pe !== undefined);

  // Downsample if too many points
  const chartData = data.length > 500
    ? data.filter((_, i) => i % Math.ceil(data.length / 500) === 0)
    : data;

  const minPrice = Math.min(...chartData.map(d => d.price));
  const maxPrice = Math.max(...chartData.map(d => d.price));

  // Compute PE range for axis if available
  const peValues = chartData.filter(d => d.pe != null).map(d => d.pe!);
  const minPe = peValues.length > 0 ? Math.min(...peValues) * 0.9 : undefined;
  const maxPe = peValues.length > 0 ? Math.max(...peValues) * 1.1 : undefined;

  const getZoneColor = (pct: number) => {
    if (pct <= 25) return '#22c55e';
    if (pct <= 50) return '#f59e0b';
    if (pct <= 75) return '#f97316';
    return '#ef4444';
  };

  return (
    <div className="pe-chart">
      <div className="pe-chart__header">
        <h4>
          {isPeBased ? 'P/E Valuation History (5Y)' : 'Price Valuation History (5Y)'}
        </h4>
        <div className="pe-chart__legend-bar">
          <span className="pe-chart__legend-item">
            <span className="pe-chart__legend-color" style={{ background: '#8884d8' }} />
            Price
          </span>
          {hasPeData && (
            <span className="pe-chart__legend-item">
              <span className="pe-chart__legend-color" style={{ background: '#a78bfa' }} />
              P/E Ratio
            </span>
          )}
          <span className="pe-chart__legend-item">
            <span className="pe-chart__legend-color" style={{ background: '#22c55e' }} />
            {isPeBased ? 'P/E Percentile' : 'Price % in 1Y Range'}
          </span>
          <span className="pe-chart__zone-labels">
            <span className="zone-zone" style={{ color: '#22c55e' }}>≤25% Cheap</span>
            <span className="zone-zone" style={{ color: '#f59e0b' }}>25-50% Fair</span>
            <span className="zone-zone" style={{ color: '#f97316' }}>50-75% Avg</span>
            <span className="zone-zone" style={{ color: '#ef4444' }}>&gt;75% Expensive</span>
          </span>
        </div>
      </div>
      <div className="pe-chart__current">
        {currentPE !== null && currentPE !== undefined && (
          <span>P/E Ratio: <strong>{currentPE.toFixed(1)}</strong>{peEstimated && ' (est.)'}</span>
        )}
        {pePercentile !== null && pePercentile !== undefined && (
          <span>
            {isPeBased ? 'P/E' : 'Price'} Percentile:{' '}
            <strong style={{ color: getZoneColor(pePercentile) }}>
              {pePercentile.toFixed(0)}%
            </strong>
            {pePercentile <= 25 ? ' (Cheap)' : pePercentile <= 50 ? ' (Fair Value)' : pePercentile <= 75 ? ' (Above Avg)' : ' (Expensive)'}
          </span>
        )}
        {!isPeBased && (
          <span className="pe-chart__fallback-note">
            ⚠️ P/E unavailable — showing price-based approximation
          </span>
        )}
      </div>
      <ResponsiveContainer width="100%" height={350}>
        <ComposedChart data={chartData} margin={{ top: 10, right: 30, left: 10, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2d3140" />
          <XAxis
            dataKey="date"
            stroke="#6b7280"
            tick={{ fontSize: 11 }}
            tickFormatter={(v: string) => v.slice(0, 7)}
          />
          <YAxis
            yAxisId="price"
            orientation="left"
            domain={[minPrice * 0.95, maxPrice * 1.05]}
            stroke="#8884d8"
            tick={{ fontSize: 11 }}
            tickFormatter={(v: number) => `$${v.toFixed(0)}`}
          />
          {hasPeData && minPe !== undefined && maxPe !== undefined && (
            <YAxis
              yAxisId="pe"
              orientation="right"
              domain={[minPe, maxPe]}
              stroke="#a78bfa"
              tick={{ fontSize: 11 }}
              tickFormatter={(v: number) => v.toFixed(1)}
            />
          )}
          <YAxis
            yAxisId="percentile"
            orientation={hasPeData ? "right" : "right"}
            domain={[0, 100]}
            stroke="#22c55e"
            tick={{ fontSize: 11 }}
            tickFormatter={(v: number) => `${v}%`}
            hide={hasPeData}
          />
          <Tooltip content={<CustomTooltip dataSource={data[0]?.data_source} />} />
          {/* Percentile zone reference lines */}
          <ReferenceLine yAxisId={hasPeData ? "percentile" : "price"} y={25} stroke="#22c55e40" strokeDasharray="6 3" />
          <ReferenceLine yAxisId={hasPeData ? "percentile" : "price"} y={50} stroke="#f59e0b40" strokeDasharray="6 3" />
          <ReferenceLine yAxisId={hasPeData ? "percentile" : "price"} y={75} stroke="#f9731640" strokeDasharray="6 3" />
          {/* Percentile area (on hidden axis for positioning, shown in tooltip) */}
          <Area
            type="monotone"
            dataKey="percentile"
            yAxisId="percentile"
            stroke="#22c55e"
            fill="#22c55e20"
            strokeWidth={2}
            name={isPeBased ? "P/E Percentile" : "Valuation"}
            connectNulls
          />
          {/* P/E line (when available) */}
          {hasPeData && (
            <Line
              type="monotone"
              dataKey="pe"
              yAxisId="pe"
              stroke="#a78bfa"
              strokeWidth={2}
              dot={false}
              name="P/E"
              connectNulls
            />
          )}
          {/* Price line */}
          <Line
            type="monotone"
            dataKey="price"
            yAxisId="price"
            stroke="#8884d8"
            strokeWidth={1.5}
            dot={false}
            name="Price"
          />
        </ComposedChart>
      </ResponsiveContainer>
      <div className="pe-chart__explanation">
        {isPeBased ? (
          <p>
            <strong>P/E Percentile</strong> shows where the current P/E ratio sits relative to its
            5-year history. 0% = cheapest P/E in 5 years, 100% = most expensive.
            The P/E line shows the estimated P/E over time (using price ratio approximation
            anchored to current P/E). A stock at all-time highs can still be cheap on P/E
            if earnings have grown faster than price.
          </p>
        ) : (
          <p>
            <strong>⚠️ P/E data is unavailable for this asset.</strong> Showing price position
            within its rolling 1-year range as a rough valuation proxy. For ETFs, P/E ratios
            are often not reported by data providers. Individual stocks always show P/E when available.
            Take this with a grain of salt — price range position doesn't account for earnings growth.
          </p>
        )}
      </div>
    </div>
  );
};