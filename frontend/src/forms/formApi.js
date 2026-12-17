import API_URL from '../apiConfig';

export async function submitPublicForm(endpoint, formData) {
  const response = await fetch(`${API_URL}/forms/${endpoint}`, {
    method: 'POST',
    body: formData,
  });

  let payload = null;
  try {
    payload = await response.json();
  } catch (_) {
    payload = null;
  }

  if (!response.ok) {
    const detail = payload?.detail;
    const message = typeof detail === 'string'
      ? detail
      : Array.isArray(detail)
        ? detail.map((d) => d.msg || JSON.stringify(d)).join(', ')
        : 'No se pudo enviar el formulario.';
    throw new Error(message);
  }

  return payload;
}
