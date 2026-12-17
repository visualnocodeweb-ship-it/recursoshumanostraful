import React, { useState } from 'react';
import FormShell from './FormShell';
import { submitPublicForm } from './formApi';
import '../PublicForms.css';

function CertificadoMedicoForm({ onBack }) {
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState(null);
  const [fileName, setFileName] = useState('');

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSending(true);
    setStatus(null);

    const form = event.target;
    const data = new FormData();
    data.append('name', form.name.value.trim());
    data.append('apellido', form.apellido.value.trim());
    data.append('fecha_emision', form.fecha_emision.value);
    data.append('cantidad_dias_reposo', form.cantidad_dias_reposo.value.trim());
    data.append('legajo', form.legajo.value.trim());
    data.append('diagnostico', form.diagnostico.value.trim());
    data.append('email', form.email.value.trim());
    if (form.certificado_adjunto.files[0]) {
      data.append('certificado_adjunto', form.certificado_adjunto.files[0]);
    }

    try {
      const result = await submitPublicForm('certificado-medico', data);
      setStatus({ type: 'success', text: `${result.message} (ID ${result.id})` });
      form.reset();
      setFileName('');
    } catch (error) {
      setStatus({ type: 'error', text: error.message });
    } finally {
      setSending(false);
    }
  };

  return (
    <FormShell title="Certificado Médico" onBack={onBack}>
      <form onSubmit={handleSubmit}>
        <div className="public-form-grid">
          <div className="public-form-field">
            <label htmlFor="name">Nombre</label>
            <input id="name" name="name" required />
          </div>
          <div className="public-form-field">
            <label htmlFor="apellido">Apellido</label>
            <input id="apellido" name="apellido" required />
          </div>
        </div>

        <div className="public-form-field">
          <label htmlFor="fecha_emision">Fecha de emisión</label>
          <input id="fecha_emision" name="fecha_emision" type="date" required />
        </div>

        <div className="public-form-field">
          <label htmlFor="cantidad_dias_reposo">Cantidad de días de reposo</label>
          <input id="cantidad_dias_reposo" name="cantidad_dias_reposo" required />
        </div>

        <div className="public-form-field">
          <label htmlFor="legajo">Legajo</label>
          <input id="legajo" name="legajo" required />
        </div>

        <div className="public-form-field">
          <label htmlFor="certificado_adjunto">Adjunto certificado</label>
          <input
            id="certificado_adjunto"
            name="certificado_adjunto"
            type="file"
            accept="image/*,.pdf"
            onChange={(e) => setFileName(e.target.files[0]?.name || '')}
          />
          {fileName ? <span className="file-name-hint">{fileName}</span> : null}
        </div>

        <div className="public-form-field">
          <label htmlFor="diagnostico">Diagnóstico</label>
          <input id="diagnostico" name="diagnostico" />
        </div>

        <div className="public-form-field">
          <label htmlFor="email">Escribir tu email personal para recibir comprobante</label>
          <input id="email" name="email" type="email" placeholder="Email Address" required />
        </div>

        <div className="public-form-actions">
          <button className="public-form-submit" type="submit" disabled={sending}>
            {sending ? 'Enviando...' : 'Enviar'}
          </button>
        </div>

        {status ? (
          <div className={`public-form-status ${status.type}`}>{status.text}</div>
        ) : null}
      </form>
    </FormShell>
  );
}

export default CertificadoMedicoForm;
