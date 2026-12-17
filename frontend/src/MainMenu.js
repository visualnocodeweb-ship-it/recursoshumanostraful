import React, { useEffect, useMemo, useState } from 'react';
import API_URL from './apiConfig';
import { getPdfHref, resolvePdfRef } from './pdfLink';
import './MainMenu.css';

const BOARDS = [
  {
    label: 'Pedidos Certificado Médico',
    module: 'Certificado Medico',
    formKey: 'certificado_medico',
    endpoint: '/sheets/data',
    typeLabel: 'Certificado Médico',
  },
  {
    label: 'Pedidos Licencia',
    module: 'Licencia',
    formKey: 'licencia',
    endpoint: '/sheets/licencia-data',
    typeLabel: 'Licencia',
  },
  {
    label: 'Pedidos 81 Inciso D',
    module: 'Formulario 81_inciso_D',
    formKey: '81_inciso_d',
    endpoint: '/sheets/formulario-81-d-data',
    typeLabel: '81 Inciso D',
  },
  {
    label: 'Pedidos 81 Inciso F',
    module: 'Formulario 81_inciso_F',
    formKey: '81_inciso_f',
    endpoint: '/sheets/formulario-81-f-data',
    typeLabel: '81 Inciso F',
  },
];

function personName(row) {
  const name = row.name || row.nombre || row.Name || '';
  const apellido = row.apellido || row.Apellido || row.surname || '';
  const full = [apellido, name].filter(Boolean).join(', ');
  return full || 'Sin nombre';
}

function normalize(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

function MainMenu({ onSelectModule }) {
  const [query, setQuery] = useState('');
  const [records, setRecords] = useState([]);
  const [loadingSearch, setLoadingSearch] = useState(false);
  const [searchError, setSearchError] = useState(null);
  const [loadedOnce, setLoadedOnce] = useState(false);

  useEffect(() => {
    let cancelled = false;

    const loadAll = async () => {
      setLoadingSearch(true);
      setSearchError(null);
      try {
        const responses = await Promise.all(
          BOARDS.map(async (board) => {
            const response = await fetch(`${API_URL}${board.endpoint}`);
            if (!response.ok) {
              throw new Error(`No se pudo cargar ${board.typeLabel}`);
            }
            const result = await response.json();
            const rows = Array.isArray(result.data) ? result.data : [];
            return rows.map((row) => ({
              ...row,
              _board: board,
              _searchName: normalize(`${row.name || row.nombre || ''} ${row.apellido || ''}`),
              _displayName: personName(row),
            }));
          })
        );
        if (!cancelled) {
          setRecords(responses.flat());
          setLoadedOnce(true);
        }
      } catch (error) {
        if (!cancelled) {
          setSearchError(error.message || 'Error al cargar el buscador');
        }
      } finally {
        if (!cancelled) setLoadingSearch(false);
      }
    };

    loadAll();
    return () => {
      cancelled = true;
    };
  }, []);

  const filtered = useMemo(() => {
    const q = normalize(query);
    if (q.length < 2) return [];
    return records
      .filter((row) => row._searchName.includes(q) || normalize(row.email).includes(q) || normalize(row.id).includes(q))
      .slice(0, 40);
  }, [query, records]);

  return (
    <div className="main-menu-container">
      <div className="menu-boards">
        {BOARDS.map((item) => (
          <button
            key={item.module}
            type="button"
            className="module-button crystal-button"
            onClick={() => onSelectModule(item.module)}
          >
            <span className="module-button-label">{item.label}</span>
          </button>
        ))}
      </div>

      <section className="global-search crystal-panel">
        <label className="global-search-label" htmlFor="global-search-input">
          Buscar en todos los pedidos
        </label>
        <input
          id="global-search-input"
          className="global-search-input"
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Nombre o apellido (mayúscula o minúscula)..."
          autoComplete="off"
        />
        <p className="global-search-hint">
          Busca en Certificado Médico, Licencia, 81 D y 81 F al mismo tiempo.
        </p>

        {loadingSearch && !loadedOnce ? (
          <p className="global-search-status">Preparando buscador...</p>
        ) : null}
        {searchError ? <p className="global-search-error">{searchError}</p> : null}

        {normalize(query).length >= 2 && !searchError ? (
          <div className="global-search-results">
            {filtered.length === 0 ? (
              <p className="global-search-status">No hay coincidencias.</p>
            ) : (
              filtered.map((row) => {
                const board = row._board;
                const pdfRef = resolvePdfRef(row.pdf_drive_id, board.formKey, row.id);
                const pdfHref = getPdfHref(pdfRef);
                return (
                  <article
                    key={`${board.formKey}-${row.id}-${row.sheet_row_number}`}
                    className="global-search-card"
                  >
                    <div className="global-search-card-top">
                      <span className="global-search-badge">{board.typeLabel}</span>
                      <strong className="global-search-name">{row._displayName}</strong>
                    </div>
                    <div className="global-search-card-actions">
                      {pdfHref ? (
                        <a
                          className="global-search-link"
                          href={pdfHref}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          Ver PDF
                        </a>
                      ) : null}
                      <button
                        type="button"
                        className="global-search-open"
                        onClick={() => onSelectModule(board.module)}
                      >
                        Ir al tablero
                      </button>
                    </div>
                  </article>
                );
              })
            )}
          </div>
        ) : null}
      </section>
    </div>
  );
}

export default MainMenu;
