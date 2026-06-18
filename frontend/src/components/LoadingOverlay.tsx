import React from 'react';

interface Props {
  message: string;
  progress?: { current: number; total: number };
  submessage?: string;
}

export const LoadingOverlay: React.FC<Props> = ({ message, progress, submessage }) => {
  const pct = progress ? Math.round((progress.current / progress.total) * 100) : null;

  return (
    <div className="loading-overlay">
      <div className="loading-overlay__content">
        <div className="loading-overlay__spinner">
          <div className="spinner">
            <div className="spinner__ring" />
          </div>
        </div>
        <h2 className="loading-overlay__title">{message}</h2>
        {progress && (
          <div className="loading-overlay__progress">
            <div className="loading-overlay__progress-bar">
              <div
                className="loading-overlay__progress-fill"
                style={{ width: `${pct}%` }}
              />
            </div>
            <span className="loading-overlay__progress-text">
              {progress.current}/{progress.total} ({pct}%)
            </span>
          </div>
        )}
        {submessage && (
          <p className="loading-overlay__sub">{submessage}</p>
        )}
      </div>
    </div>
  );
};