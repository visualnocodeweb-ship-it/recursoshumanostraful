import React, { useState } from 'react';
import FormShell from './FormShell';
import { submitPublicForm } from './formApi';
import '../PublicForms.css';

function LicenciaForm({ onBack }) {
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState(null);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSending(true);
    setStatus(null);

    const form = event.target;
    const data = new FormData();
    data.append('fecha', form.fecha.value);
    data.append('name', form.name.value.trim());
    data.append('apellido', form.apellido.value.trim());
    data.append('cuil', form.cuil.value.trim());
    data.append('articulo_solicitado', form.articulo_solicitado.value.trim());
    data.append('cantidad_dias', form.cantidad_dias.value.trim());
    data.append('desde', form.desde.value);
    data.append('dias_viaje', form.dias_viaje.value);
    data.append('cantidad_dias_viaje', form.cantidad_dias_viaje.value.trim());
    data.append('anio_licencia', form.anio_licencia.value.trim());
    data.append('provincia_localidad', form.provincia_localidad.value.trim());
    data.append('reintegro_laboral', form.reintegro_laboral.value);
    data.append('legajo', form.legajo.value.trim());
    data.append('email', form.email.value.trim());

    try {
      const result = await submitPublicForm('licencia', data);
      setStatus({ type: 'success', text: `${result.message} (ID ${result.id})` });
      form.reset();
    } catch (error) {
      setStatus({ type: 'error', text: error.message });
    } finally {
      setSending(false);
    }
  };

  return (
    <FormShell title="Solicitud de Licencia" onBack={onBack}>
      <form onSubmit={handleSubmit}>
        <div className="public-form-field">
          <label htmlFor="fecha">Fecha</label>
          <input id="fecha" name="fecha" type="date" required />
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
          <label htmlFor="cuil">CUIL</label>
          <input id="cuil" name="cuil" />
        </div>

        <div className="public-form-field">
          <label htmlFor="articulo_solicitado">Artículo Solicitado</label>
          <input id="articulo_solicitado" name="articulo_solicitado" />
        </div>

        <div className="public-form-field">
          <label htmlFor="cantidad_dias">Cantidad de días</label>
          <input id="cantidad_dias" name="cantidad_dias" />
        </div>

        <div className="public-form-field">
          <label htmlFor="desde">Licencia a partir del día (Desde)</label>
          <input id="desde" name="desde" type="date" required />
        </div>

        <div className="public-form-field">
          <label htmlFor="dias_viaje">Solicito días de viajes</label>
          <select id="dias_viaje" name="dias_viaje" defaultValue="">
            <option value="">- Select -</option>
            <option value="Si">Sí</option>
            <option value="No">No</option>
          </select>
        </div>

        <div className="public-form-field">
          <label htmlFor="cantidad_dias_viaje">
            En caso de solicitar cantidad de días de viaje: indicar cantidad
          </label>
          <input id="cantidad_dias_viaje" name="cantidad_dias_viaje" />
        </div>

        <div className="public-form-field">
          <label htmlFor="anio_licencia">Año de Licencia</label>
          <input id="anio_licencia" name="anio_licencia" />
        </div>

        <div className="public-form-field">
          <label htmlFor="provincia_localidad">Provincia/Localidad</label>
          <input id="provincia_localidad" name="provincia_localidad" />
        </div>

        <div className="public-form-field">
          <label htmlFor="reintegro_laboral">Reintegro Laboral (Hasta)</label>
          <input id="reintegro_laboral" name="reintegro_laboral" type="date" required />
        </div>

        <div className="public-form-field">
          <label htmlFor="legajo">Legajo</label>
          <input id="legajo" name="legajo" required />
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

export default LicenciaForm;
