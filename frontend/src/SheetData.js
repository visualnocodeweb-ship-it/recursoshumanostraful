import React, { useEffect, useState, useMemo } from 'react';
import './SheetData.css'; // Will create this file for card-specific styles
import API_URL from './apiConfig'; // Import the API URL
import { getPdfHref, resolvePdfRef } from './pdfLink';

// Nuevo componente Card para manejar la lógica de colapsado
function DataCard({ row, headers }) {
  const [isExpanded, setIsExpanded] = useState(false);
  const [isSendingEmail, setIsSendingEmail] = useState(false); // Nuevo estado para el envío de email
  const [emailSendStatus, setEmailSendStatus] = useState(null); // 'success', 'error'
  const [emailSendError, setEmailSendError] = useState(null); // Mensaje de error
  const [imageFailed, setImageFailed] = useState(false);

  const toggleExpand = () => {
    setIsExpanded(!isExpanded);
  };

  const nameHeader = headers.find(h => ['nombre', 'name'].includes(h.toLowerCase()));
  const surnameHeader = headers.find(h => ['apellido', 'surname', 'legajo'].includes(h.toLowerCase()));
  const emailHeader = headers.find(h => ['email'].includes(h.toLowerCase())); // Encontrar el encabezado del email
  const certificadoAdjuntoHeader = headers.find(h => h.toLowerCase() === 'certificado_adjunto');
  const certificadoAdjuntoUrl = certificadoAdjuntoHeader ? row[certificadoAdjuntoHeader] : null;

  const hiddenItems = headers.filter(header =>
    header !== nameHeader && header !== surnameHeader && header !== 'pdf_drive_id' && header !== emailHeader && header !== certificadoAdjuntoHeader
  );

  const pdfDriveId = resolvePdfRef(row['pdf_drive_id'], 'certificado_medico', row.id || row['id']);
  const hasPdfLink = !!pdfDriveId;
  const recipientEmail = emailHeader ? row[emailHeader] : null;
  // En producción el PDF se regenera al enviar si el disco de Render se borró
  const canSendEmail = !!recipientEmail;

  const handleSendPdfEmail = async () => {
    if (!canSendEmail) return;

    setIsSendingEmail(true);
    setEmailSendStatus(null);
    setEmailSendError(null);

    try {
      const response = await fetch(`${API_URL}/send_pdf_email`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          pdf_drive_id: pdfDriveId,
          recipient_email: recipientEmail,
          subject: `Autorización de ${row[nameHeader] || ''} ${row[surnameHeader] || ''}`, // Asunto dinámico
          body_text: `Estimado/a,\n\nAdjuntamos la autorización de ${row[nameHeader] || ''} ${row[surnameHeader] || ''}.\n\nSaludos,\nRecursos Humanos Traful`,
          filename: `Autorizacion_${row[nameHeader] || ''}_${row[surnameHeader] || ''}.pdf`, // Nombre de archivo sugerido
          sheet_row_number: row['sheet_row_number'],
          sheet_name: 'certificado_medico',
          update_column_letter: 'J'
        }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || 'Error al enviar el email.');
      }

      setEmailSendStatus('success');
    } catch (error) {
      console.error('Error sending email:', error);
      setEmailSendStatus('error');
      setEmailSendError(error.message);
    } finally {
      setIsSendingEmail(false);
    }
  };

  return (
    <div className="data-card">
      <div className="card-header-row">
        <div className="name-surname-container">
          {nameHeader || surnameHeader ? (
            <span className="card-main-info combined-name">
              {`${row[surnameHeader] || '-'}, ${row[nameHeader] || '-'}`}
            </span>
          ) : (
            <span className="card-main-info combined-name">
              {(headers.length > 0 ? (row[headers[0]] || '-') : '') +
               (headers.length > 1 ? (', ' + (row[headers[1]] || '-')) : '')}
            </span>
          )}
        </div>
        {(hiddenItems.length > 0 || hasPdfLink || canSendEmail) && ( // Incluir canSendEmail para el toggle
          <button onClick={toggleExpand} className="toggle-button">
            {isExpanded ? '-' : '+'}
          </button>
        )}
      </div>

      {isExpanded && (
        <>
          {hasPdfLink && (
            <div className="card-item hidden-item pdf-link-item">
              <span className="card-label">PDF:</span>
              <span className="card-value">
                <a href={getPdfHref(pdfDriveId)} target="_blank" rel="noopener noreferrer">
                  Ver PDF
                </a>
              </span>
            </div>
          )}

          {/* Mostrar imagen del certificado adjunto si existe */}
          {certificadoAdjuntoUrl && (
            <div className="card-item hidden-item certificado-image-item">
              <span className="card-label">Certificado Adjunto:</span>
              <div className="certificado-image-container">
                {!imageFailed ? (
                  <img
                    src={certificadoAdjuntoUrl}
                    alt="Certificado adjunto"
                    className="certificado-image"
                    onError={() => setImageFailed(true)}
                    onClick={() => {
                      if (String(certificadoAdjuntoUrl).startsWith('data:')) return;
                      window.open(certificadoAdjuntoUrl, '_blank');
                    }}
                  />
                ) : (
                  <span className="card-value">
                    No se pudo cargar la imagen (archivo perdido en el servidor).
                    {String(certificadoAdjuntoUrl).startsWith('http') ? (
                      <>
                        {' '}
                        <a href={certificadoAdjuntoUrl} target="_blank" rel="noopener noreferrer">
                          Intentar abrir link
                        </a>
                      </>
                    ) : null}
                  </span>
                )}
              </div>
            </div>
          )}

          {/* Nuevo botón "Enviar autorización" */}
          <div className="card-item hidden-item">
            <button
              onClick={handleSendPdfEmail}
              disabled={!canSendEmail || isSendingEmail}
              className={`send-email-button ${isSendingEmail ? 'sending' : ''} ${emailSendStatus || ''}`}
            >
              {isSendingEmail ? 'Enviando...' : 'Enviar autorización'}
            </button>
            {emailSendStatus === 'success' && <span className="email-status success">✓ Enviado</span>}
            {emailSendStatus === 'error' && <span className="email-status error">✗ Error: {emailSendError}</span>}
          </div>

          {/* Render other hidden items */}
          {hiddenItems.map((header, index) => (
            <div key={index} className="card-item hidden-item">
              <span className="card-label">{header}:</span>
              {/* If original 'certificado_adjunto' was present and there's no pdfDriveId, show it as a fallback link */}
              {header.toLowerCase() === 'certificado_adjunto' && row[header] ? (
                <span className="card-value">
                  <a href={row[header]} target="_blank" rel="noopener noreferrer">{row[header]}</a>
                </span>
              ) : (
                <span className="card-value">{row[header] || '-'}</span>
              )}
            </div>
          ))}
          
          {/* Message if no PDF link and no other hidden items to show */}
          {!hasPdfLink && hiddenItems.length === 0 && (
            <div className="card-item hidden-item">
              <span className="card-value no-pdf-message">No hay detalles adicionales.</span>
            </div>
          )}
        </>
      )}
    </div>
  );
}


function SheetData({ onBackToMenu }) { // Accept onBackToMenu prop
  const [data, setData] = useState({ headers: [], data: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [currentPage, setCurrentPage] = useState(1);
  const recordsPerPage = 10;

  useEffect(() => {
    const fetchSheetData = async () => {
      try {
        const spreadsheetId = '1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA'; // Tu ID de Google Sheet
        const rangeName = 'certificado_medico!A1:Z'; // Tu nombre de hoja y rango. 'Z' para leer hasta el final.

        const requestUrl = `${API_URL}/sheets/data?spreadsheet_id=${spreadsheetId}&range_name=${rangeName}`;


        const response = await fetch(requestUrl);
        
        if (!response.ok) {
          throw new Error(`HTTP error! status: ${response.status}`);
        }
        const result = await response.json();
        // Reverse the data array to show latest first
        setData({ headers: result.headers, data: result.data.slice().reverse() });
      } catch (e) {
        setError(e);
      } finally {
        setLoading(false);
      }
    };

    fetchSheetData();
  }, []);

  const filteredData = useMemo(() => {
    if (!searchTerm) {
      return data.data;
    }
    return data.data.filter(row =>
      Object.values(row).some(value =>
        String(value).toLowerCase().includes(searchTerm.toLowerCase())
      )
    );
  }, [data.data, searchTerm]);

  // Pagination logic
  const indexOfLastRecord = currentPage * recordsPerPage;
  const indexOfFirstRecord = indexOfLastRecord - recordsPerPage;
  const currentRecords = filteredData.slice(indexOfFirstRecord, indexOfLastRecord);
  const nPages = Math.ceil(filteredData.length / recordsPerPage);

  const paginate = (pageNumber) => setCurrentPage(pageNumber);

  if (loading) return <div className="loading-message">Cargando datos de Google Sheet...</div>;
  if (error) return <div className="error-message">Error: {error.message}</div>;

  return (
    <div className="sheet-data-wrapper">
      <div className="controls-container">
        <button onClick={onBackToMenu} className="back-button">← Volver al Menú</button>
        <input
          type="text"
          placeholder="Buscar en los registros..."
          className="search-bar"
          onChange={(e) => {
            setSearchTerm(e.target.value);
            setCurrentPage(1); // Reset to first page on new search
          }}
        />
      </div>

      <div className="sheet-data-container">
        {currentRecords.length > 0 ? (
          currentRecords.map((row) => (
            <DataCard key={row['sheet_row_number'] || JSON.stringify(row)} row={row} headers={data.headers} />
          ))
        ) : (
          <p className="no-data-message">No se encontraron registros.</p>
        )}
      </div>
      
      {nPages > 1 && (
        <div className="pagination">
          <button
            onClick={() => paginate(currentPage - 1)}
            disabled={currentPage === 1}
          >
            Anterior
          </button>
          <span>Página {currentPage} de {nPages}</span>
          <button
            onClick={() => paginate(currentPage + 1)}
            disabled={currentPage === nPages}
          >
            Siguiente
          </button>
        </div>
      )}
    </div>
  );
}

export default SheetData;