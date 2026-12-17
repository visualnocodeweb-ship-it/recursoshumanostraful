import React, { useState } from 'react';
import './LoginGate.css';

const ADMIN_USER = 'admin';
const ADMIN_PASS = 'admintraful';
export const AUTH_STORAGE_KEY = 'traful_rrhh_admin_auth';

export function isAdminAuthenticated() {
  return sessionStorage.getItem(AUTH_STORAGE_KEY) === '1';
}

export function clearAdminAuth() {
  sessionStorage.removeItem(AUTH_STORAGE_KEY);
}

function LoginGate({ onSuccess }) {
  const [usuario, setUsuario] = useState('');
  const [clave, setClave] = useState('');
  const [error, setError] = useState('');

  const handleSubmit = (event) => {
    event.preventDefault();
    if (usuario.trim() === ADMIN_USER && clave === ADMIN_PASS) {
      sessionStorage.setItem(AUTH_STORAGE_KEY, '1');
      setError('');
      onSuccess();
      return;
    }
    setError('Usuario o clave incorrectos.');
  };

  return (
    <div className="login-page">
      <div className="login-card">
        <img
          src="/branding/logo-traful.png"
          alt="Comisión de Fomento Villa Traful"
          className="login-logo"
        />
        <h1>Portal de Recursos Humanos</h1>
        <p className="login-subtitle">Acceso administración</p>

        <form className="login-form" onSubmit={handleSubmit}>
          <label htmlFor="usuario">Usuario</label>
          <input
            id="usuario"
            name="usuario"
            autoComplete="username"
            value={usuario}
            onChange={(e) => setUsuario(e.target.value)}
            required
          />

          <label htmlFor="clave">Clave</label>
          <input
            id="clave"
            name="clave"
            type="password"
            autoComplete="current-password"
            value={clave}
            onChange={(e) => setClave(e.target.value)}
            required
          />

          {error ? <div className="login-error">{error}</div> : null}

          <button type="submit" className="login-submit">
            Ingresar
          </button>
        </form>
      </div>
    </div>
  );
}

export default LoginGate;
