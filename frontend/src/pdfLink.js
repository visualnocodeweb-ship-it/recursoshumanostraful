import API_URL from './apiConfig';

export function getPdfHref(pdfDriveId) {
  if (!pdfDriveId) return null;
  if (String(pdfDriveId).startsWith('local:')) {
    const [, formKey, fileId] = String(pdfDriveId).split(':');
    return `${API_URL}/files/pdfs/${formKey}/${fileId}.pdf`;
  }
  return `https://drive.google.com/uc?export=download&id=${pdfDriveId}`;
}
