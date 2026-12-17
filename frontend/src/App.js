import React, { useEffect, useState } from 'react';
import './App.css';
import SheetData from './SheetData';
import LicenciaData from './LicenciaData';
import Formulario81DData from './Formulario81DData';
import Formulario81FData from './Formulario81FData';
import MainMenu from './MainMenu';
import CertificadoMedicoForm from './forms/CertificadoMedicoForm';
import LicenciaForm from './forms/LicenciaForm';
import Formulario81DForm from './forms/Formulario81DForm';
import Formulario81FForm from './forms/Formulario81FForm';
import LoginGate, { clearAdminAuth, isAdminAuthenticated } from './LoginGate';

const FORM_ROUTES = {
  '/formulario/certificado-medico': 'form-certificado',
  '/formulario/licencia': 'form-licencia',
  '/formulario/81-inciso-d': 'form-81d',
  '/formulario/81-inciso-f': 'form-81f',
};

function readHashRoute() {
  const hash = window.location.hash.replace(/^#/, '') || '/';
  return FORM_ROUTES[hash] || null;
}

function App() {
  const [selectedModule, setSelectedModule] = useState(null);
  const [formRoute, setFormRoute] = useState(() => readHashRoute());
  const [isAuthenticated, setIsAuthenticated] = useState(() => isAdminAuthenticated());

  useEffect(() => {
    const onHashChange = () => setFormRoute(readHashRoute());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  const goHome = () => {
    window.location.hash = '';
    setFormRoute(null);
    setSelectedModule(null);
  };

  const handleSelectModule = (moduleName) => {
    setSelectedModule(moduleName);
  };

  const handleBackToMenu = () => {
    setSelectedModule(null);
  };

  const handleLogout = () => {
    clearAdminAuth();
    setIsAuthenticated(false);
    setSelectedModule(null);
  };

  const isPublicForm = Boolean(formRoute);

  const renderContent = () => {
    if (formRoute === 'form-certificado') {
      return <CertificadoMedicoForm onBack={null} />;
    }
    if (formRoute === 'form-licencia') {
      return <LicenciaForm onBack={null} />;
    }
    if (formRoute === 'form-81d') {
      return <Formulario81DForm onBack={null} />;
    }
    if (formRoute === 'form-81f') {
      return <Formulario81FForm onBack={null} />;
    }

    if (!isAuthenticated) {
      return <LoginGate onSuccess={() => setIsAuthenticated(true)} />;
    }

    switch (selectedModule) {
      case 'Certificado Medico':
        return <SheetData onBackToMenu={handleBackToMenu} />;
      case 'Licencia':
        return <LicenciaData onBackToMenu={handleBackToMenu} />;
      case 'Formulario 81_inciso_D':
        return <Formulario81DData onBackToMenu={handleBackToMenu} />;
      case 'Formulario 81_inciso_F':
        return <Formulario81FData onBackToMenu={handleBackToMenu} />;
      default:
        return <MainMenu onSelectModule={handleSelectModule} />;
    }
  };

  // Pantalla de login a pantalla completa (sin header del tablero)
  if (!isPublicForm && !isAuthenticated) {
    return (
      <div className="App">
        {renderContent()}
      </div>
    );
  }

  return (
    <div className="App">
      <header className="App-header">
        <div className="header-brand">
          <img
            src="/branding/escudo-traful.png"
            alt="Villa Traful"
            className="header-escudo"
          />
          <h1>{isPublicForm ? 'Formularios RRHH Traful' : 'Tablero de Recursos Humanos'}</h1>
        </div>
        <div className="header-actions">
          <img
            src="/branding/logo-traful.png"
            alt="Comisión de Fomento Villa Traful"
            className="header-logo"
          />
          {!isPublicForm && isAuthenticated ? (
            <button type="button" className="logout-button" onClick={handleLogout}>
              Salir
            </button>
          ) : null}
        </div>
      </header>

      <main>
        {renderContent()}
      </main>
    </div>
  );
}

export default App;
