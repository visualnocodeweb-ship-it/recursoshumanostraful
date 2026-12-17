import API_URL from './apiConfig';

const FORM_FILE_LABELS = {
  certificado_medico: 'Certificado_Medico',
  licencia: 'Licencia',
  '81_inciso_d': 'Formulario_81_Inciso_D',
  '81_inciso_f': 'Formulario_81_Inciso_F',
};

function titleCaseName(value) {
  return String(value || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1).toLowerCase())
    .join(' ');
}

function asciiSlug(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^A-Za-z0-9._-]+/g, '_')
    .replace(/^_+|_+$/g, '') || 'archivo';
}

export function buildPdfFilename(formKey, name, apellido, { aprobado = true } = {}) {
  const kind = aprobado ? 'Autorizacion' : 'Comprobante';
  const label = FORM_FILE_LABELS[formKey] || formKey;
  const person = titleCaseName(`${name || ''} ${apellido || ''}`.trim());
  const parts = [kind, label];
  if (person) parts.push(person);
  return `${parts.map(asciiSlug).join('_')}.pdf`;
}

export function resolvePdfRef(pdfDriveId, formKey, recordId) {
  // Preferimos siempre regenerar por id de fila (Drive viejo suele no abrirse).
  if (formKey && recordId) return `local:${formKey}:${recordId}`;
  if (pdfDriveId && String(pdfDriveId).startsWith('local:')) return pdfDriveId;
  return pdfDriveId || null;
}

export function getPdfHref(pdfDriveId) {
  if (!pdfDriveId) return null;
  const value = String(pdfDriveId);
  // Token local o cualquier id de Drive viejo: regeneramos desde la planilla
  if (value.startsWith('local:')) {
    const [, formKey, fileId] = value.split(':');
    return `${API_URL}/forms/pdf/${formKey}/${fileId}?aprobado=true`;
  }
  // Si el tablero aún manda un Drive id, no lo usamos (suele pedir login / 404).
  // Los boards ya pasan resolvePdfRef(local:...).
  return `https://drive.google.com/uc?export=download&id=${value}`;
}
