import React from 'react';
import './MainMenu.css';

function MainMenu({ onSelectModule }) {
  const boards = [
    { label: 'Pedidos Certificado Médico', module: 'Certificado Medico' },
    { label: 'Pedidos Licencia', module: 'Licencia' },
    { label: 'Pedidos 81 Inciso D', module: 'Formulario 81_inciso_D' },
    { label: 'Pedidos 81 Inciso F', module: 'Formulario 81_inciso_F' },
  ];

  return (
    <div className="main-menu-container">
      {boards.map((item) => (
        <button
          key={item.module}
          className="module-button"
          onClick={() => onSelectModule(item.module)}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}

export default MainMenu;
