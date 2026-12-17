import React from 'react';
import './LoadingPanel.css';

function LoadingPanel({ label = 'Cargando' }) {
  return (
    <div className="loading-panel" role="status" aria-live="polite">
      <div className="loading-orb">
        <span className="loading-orb-ring" />
        <span className="loading-orb-core" />
      </div>
      <p className="loading-panel-label">{label}</p>
      <div className="loading-dots" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
    </div>
  );
}

export default LoadingPanel;
