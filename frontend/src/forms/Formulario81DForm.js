import React, { useState } from 'react';
import FormShell from './FormShell';
import { submitPublicForm } from './formApi';
import '../PublicForms.css';

const LEGAL =
  'Por intermedio de la presente, solicito a usted, de acuerdo a lo estipulado en el Artículo 81° INCISO D: del Convenio Colectivo de Trabajo General Ley 3373 de la Provincia del Neuquén.';

function Formulario81DForm({ onBack }) {
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState(null);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSending(true);
    setStatus(null);

    const form = event.target;
    const data = new FormData();
    data.append('legajo', form.legajo.value.trim());
    data.append('fecha_solicitud_permiso', form.fecha_solicitud_permiso.value);
    data.append('fecha_solicitud_para_el_dia', form.fecha_solicitud_para_el_dia.value);
    data.append('motivos', form.motivos.value.trim());
    data.append('name', form.name.value.trim());
    data.append('apellido', form.apellido.value.trim());
    data.append('email', form.email.value.trim());

    try {
      const result = await submitPublicForm('81-inciso-d', data);
      setStatus({ type: 'success', text: `${result.message} (ID ${result.id})` });
      form.reset();
    } catch (error) {
      setStatus({ type: 'error', text: error.message });
    } finally {
      setSending(false);
    }
  };

  return (
    <FormShell
      title="SOLICITUD DE PERMISO - ARTÍCULO 81° INCISO –D-"
      legalText={LEGAL}
      onBack={onBack}
    >
      <form onSubmit={handleSubmit}>
        <div className="public-form-field">
          <label htmlFor="legajo">LEGAJO Nº</label>
          <input id="legajo" name="legajo" required />
        </div>

        <div className="public-form-field">
          <label htmlFor="fecha_solicitud_permiso">Fecha de solicitud de permiso</label>
          <input id="fecha_solicitud_permiso" name="fecha_solicitud_permiso" type="date" required />
        </div>

        <div className="public-form-field">
          <label htmlFor="fecha_solicitud_para_el_dia">
            Fecha de solicitud de permiso para inasistir el día
          </label>
          <input
            id="fecha_solicitud_para_el_dia"
            name="fecha_solicitud_para_el_dia"
            type="date"
            required
          />
        </div>

        <div className="public-form-field">
          <label htmlFor="motivos">Fundo el presente pedido Por motivos</label>
          <textarea id="motivos" name="motivos" required />
        </div>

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
          <label htmlFor="email">Email</label>
          <input id="email" name="email" type="email" placeholder="Escribir tu email personal" required />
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

export default Formulario81DForm;
