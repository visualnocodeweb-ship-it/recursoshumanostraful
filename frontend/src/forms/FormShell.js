import React from 'react';
import '../PublicForms.css';

function FormShell({ title, legalText, children, onBack }) {
  return (
    <div className="public-form-page">
      <div className="public-form-card">
        <div className="public-form-brand">
          <img
            src="/branding/logo-traful.png"
            alt="Comisión de Fomento Villa Traful"
            className="public-form-logo"
          />
        </div>
        <h2>{title}</h2>
        {legalText ? <p className="public-form-legal">{legalText}</p> : null}
        {children}
        {onBack ? (
          <div className="public-form-actions" style={{ marginTop: 16 }}>
            <button type="button" className="public-form-secondary" onClick={onBack}>
              Volver
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
}

export default FormShell;
