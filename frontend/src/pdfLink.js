import API_URL from './apiConfig';

export function resolvePdfRef(pdfDriveId, formKey, recordId) {
  if (pdfDriveId) return pdfDriveId;
  if (formKey && recordId) return `local:${formKey}:${recordId}`;
  return null;
}

export function getPdfHref(pdfDriveId) {
  if (!pdfDriveId) return null;
  if (String(pdfDriveId).startsWith('local:')) {
    const [, formKey, fileId] = String(pdfDriveId).split(':');
    // Regenera el PDF si el disco de Render ya no tiene el archivo
    return `${API_URL}/forms/pdf/${formKey}/${fileId}?aprobado=true`;
  }
  return `https://drive.google.com/uc?export=download&id=${pdfDriveId}`;
}
