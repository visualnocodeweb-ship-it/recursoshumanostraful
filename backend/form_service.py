"""Alta de formularios RRHH: Google Sheets + PDF (sin WordPress/n8n)."""

from __future__ import annotations

import base64
import io
import mimetypes
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
import resend
from fastapi import HTTPException, UploadFile
from PIL import Image

from pdf_builder import build_authorization_pdf

ADMIN_BOARD_URL = os.getenv("ADMIN_BOARD_URL", "https://frontend-hxrk.onrender.com/")
ADMIN_NOTIFY_EMAILS = [
    e.strip()
    for e in os.getenv(
        "ADMIN_NOTIFY_EMAILS",
        "comisiondefomentovillatraful@gmail.com,rrhhtraful@gmail.com",
    ).split(",")
    if e.strip()
]
FORM_LABELS = {
    "certificado_medico": "Certificado Médico",
    "licencia": "Licencia",
    "81_inciso_d": "Formulario 81 Inciso D",
    "81_inciso_f": "Formulario 81 Inciso F",
}

# Google Sheets limita celdas ~50k caracteres. Guardamos la imagen comprimida
# como data URI para que sobreviva redeploys de Render (disco efímero).
SHEET_CELL_LIMIT = 48000
SHEET_NAME_TO_FORM = {
    "certificado_medico": "certificado_medico",
    "licencia": "licencia",
    "81_inciso_D": "81_inciso_d",
    "81_inciso_d": "81_inciso_d",
    "81_inciso_F": "81_inciso_f",
    "81_inciso_f": "81_inciso_f",
}

SPREADSHEET_ID = "1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA"
STORAGE_ROOT = Path(__file__).resolve().parent / "storage"
PDF_ROOT = STORAGE_ROOT / "pdfs"
ATTACH_ROOT = STORAGE_ROOT / "adjuntos"

FORM_CONFIG = {
    "certificado_medico": {
        "sheet": "certificado_medico",
        "range": "certificado_medico!A1:J",
        "drive_folder_id": "1-VzmLOGyhuWp9d26VcxOdI1JL8q7c5bG",
        "headers": [
            "name",
            "apellido",
            "fecha de emision",
            "cantidad de dias de reposo",
            "certificado_adjunto",
            "email",
            "id",
            "legajo",
            "Hora_carga_certificado",
            "diagnostico",
        ],
        "pdf_title": "Autorización - Certificado Médico",
    },
    "licencia": {
        "sheet": "licencia",
        # A1:V incluye columnas viejas de Fluent (articulo, licencia a partir de, etc.)
        "range": "licencia!A1:V",
        "drive_folder_id": "13QIHa4FES-bXp0rZsc6FNpi3xgfDB7hH",
        "headers": [
            "fecha",
            "name",
            "apellido",
            "legajo",
            "dni",
            "solicito",
            "desde",
            "hasta",
            "observaciones",
            "email",
            "id",
            "hora_creado_formulario",
        ],
        "pdf_title": "Solicitud de Licencia",
    },
    "81_inciso_d": {
        "sheet": "81_inciso_D",
        "range": "81_inciso_D!A1:J",
        "drive_folder_id": "1QAwBtekeHsHU-6bUjn7ug2QgSElHtC8o",
        "headers": [
            "legajo",
            "fecha_solicitud_permiso",
            "fecha_solicitud_para_el_dia",
            "motivos",
            "name",
            "apellido",
            "email",
            "id",
            "hora_envio",
            "Envio",
        ],
        "pdf_title": "Solicitud de Permiso - Art. 81 Inciso D",
    },
    "81_inciso_f": {
        "sheet": "81_inciso_F",
        "range": "81_inciso_F!A1:J",
        "drive_folder_id": "1mi00TEyRbjaOosGwyFjsSo-OrFRGcF9d",
        "headers": [
            "id",
            "legajo",
            "fecha_solicitud",
            "fecha_solicitud_permiso",
            "motivos",
            "name",
            "apellido",
            "email",
            "hora_de_envio",
            "Envio",
        ],
        "pdf_title": "Solicitud de Permiso - Art. 81 Inciso F",
    },
}


def ensure_storage() -> None:
    for form_key in FORM_CONFIG:
        (PDF_ROOT / form_key).mkdir(parents=True, exist_ok=True)
        (ATTACH_ROOT / form_key).mkdir(parents=True, exist_ok=True)


def now_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def local_pdf_token(form_key: str, file_id: str) -> str:
    return f"local:{form_key}:{file_id}"


def parse_local_pdf_token(token: str | None) -> tuple[str, str] | None:
    if not token or not str(token).startswith("local:"):
        return None
    parts = str(token).split(":", 2)
    if len(parts) != 3:
        return None
    return parts[1], parts[2]


def local_pdf_path(form_key: str, file_id: str) -> Path:
    return PDF_ROOT / form_key / f"{file_id}.pdf"


def resolve_local_pdf_bytes(token: str) -> bytes:
    parsed = parse_local_pdf_token(token)
    if not parsed:
        raise FileNotFoundError("Token local inválido")
    form_key, file_id = parsed
    path = local_pdf_path(form_key, file_id)
    if not path.exists():
        raise FileNotFoundError(f"No existe PDF local {path}")
    return path.read_bytes()


def find_local_pdf_token(form_key: str, sheet_id_value: str | None) -> str | None:
    """Token solo si el PDF existe en disco."""
    if not sheet_id_value:
        return None
    value = str(sheet_id_value).strip()
    if not value:
        return None
    path = local_pdf_path(form_key, value)
    if path.exists():
        return local_pdf_token(form_key, value)
    return None


def fallback_local_pdf_token(form_key: str, sheet_id_value: str | None) -> str | None:
    """Si no hay Drive ni archivo local, permite regenerar PDF por id de fila."""
    if not sheet_id_value:
        return None
    value = str(sheet_id_value).strip()
    if not value:
        return None
    return local_pdf_token(form_key, value)


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return cleaned or "adjunto"


def _ascii_slug(text: str) -> str:
    """Quita acentos y deja un nombre de archivo seguro."""
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return _safe_filename(ascii_text.replace(" ", "_"))


def build_pdf_filename(
    form_key: str,
    name: str | None = None,
    apellido: str | None = None,
    *,
    aprobado: bool = True,
    record_id: str | None = None,
) -> str:
    """Ej: Autorizacion_Certificado_Medico_Anahi_Olivero.pdf"""
    kind = "Autorizacion" if aprobado else "Comprobante"
    label = FORM_LABELS.get(form_key, form_key)
    person = title_case_name(f"{name or ''} {apellido or ''}".strip())
    parts = [kind, label]
    if person:
        parts.append(person)
    elif record_id:
        parts.append(str(record_id))
    return f"{'_'.join(_ascii_slug(p) for p in parts if p)}.pdf"


def compress_image_for_sheet(content: bytes) -> tuple[str, bytes]:
    """Comprime imagen a data URI JPEG que entre en una celda de Sheets."""
    im = Image.open(io.BytesIO(content)).convert("RGB")
    max_side = 1280
    w, h = im.size
    scale = min(1.0, max_side / max(w, h))
    if scale < 1.0:
        im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)

    quality = 80
    raw = content
    uri = ""
    while quality >= 35:
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
        raw = buf.getvalue()
        uri = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
        if len(uri) <= SHEET_CELL_LIMIT:
            return uri, raw
        quality -= 10
        max_side = int(max_side * 0.85)
        w, h = im.size
        im = im.resize((max(1, int(w * 0.85)), max(1, int(h * 0.85))), Image.Resampling.LANCZOS)

    # Último recurso: guardar igual (puede fallar al escribir en Sheets si es enorme)
    return uri, raw


def load_attachment_bytes(value: str | None) -> bytes | None:
    if not value:
        return None
    value = str(value).strip()
    if value.startswith("data:image"):
        try:
            _, b64 = value.split(",", 1)
            return base64.b64decode(b64)
        except Exception:
            return None
    if value.startswith("http://") or value.startswith("https://"):
        try:
            resp = requests.get(value, timeout=30)
            if resp.ok and resp.content:
                return resp.content
        except Exception:
            return None
    return None


def title_case_name(value: str | None) -> str:
    """Capitaliza la primera letra de cada palabra (anahi olivero -> Anahi Olivero)."""
    text = str(value or "").strip()
    if not text:
        return ""
    return " ".join(part[:1].upper() + part[1:].lower() if part else "" for part in text.split())


def _row_get(row: dict[str, Any], *keys: str) -> str:
    """Busca un valor probando varios nombres de columna (Fluent + formularios nuevos)."""
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for key in keys:
        value = lowered.get(key.lower())
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def format_display_date(value: str | None) -> str:
    """Normaliza fechas a DD/MM/AAAA cuando se puede."""
    text = str(value or "").strip()
    if not text:
        return ""
    # 2026-03-20 (input date HTML)
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", text)
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    # 14.12.2026 12:00 PM / 14.12.2026
    m = re.match(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})", text)
    if m:
        return f"{int(m.group(1)):02d}/{int(m.group(2)):02d}/{m.group(3)}"
    # 04/01/2027
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", text)
    if m:
        return f"{int(m.group(1)):02d}/{int(m.group(2)):02d}/{m.group(3)}"
    return text


def _format_pdf_fields(fields: list[tuple[str, str]]) -> list[tuple[str, str]]:
    name_labels = {"nombre", "apellido"}
    formatted: list[tuple[str, str]] = []
    for label, value in fields:
        if str(label).strip().lower() in name_labels:
            formatted.append((label, title_case_name(value)))
        else:
            formatted.append((label, str(value or "")))
    return formatted


def _pdf_fields_from_row(form_key: str, row: dict[str, Any]) -> list[tuple[str, str]]:
    if form_key == "certificado_medico":
        fields = [
            ("Nombre", str(row.get("name") or "")),
            ("Apellido", str(row.get("apellido") or "")),
            ("Fecha de emisión", str(row.get("fecha de emision") or "")),
            ("Días de reposo", str(row.get("cantidad de dias de reposo") or "")),
            ("Legajo", str(row.get("legajo") or "")),
            ("Diagnóstico", str(row.get("diagnostico") or "")),
            ("Email", str(row.get("email") or "")),
        ]
    elif form_key == "licencia":
        fecha_solicitud = format_display_date(_row_get(row, "fecha"))
        desde = format_display_date(
            _row_get(row, "desde", "licencia a partir de", "licencia a partir del dia")
        )
        hasta = format_display_date(
            _row_get(row, "hasta", "reintegro laboral", "reintegro")
        )
        solicito = _row_get(row, "solicito", "articulo solicitado", "artículo solicitado")
        cantidad_dias = _row_get(row, "cantidad de dias", "cantidad de días")
        anio = _row_get(row, "año de licencia", "anio de licencia", "anio_licencia")
        dias_viaje = _row_get(row, "solicito dias de viaje", "días de viaje", "dias_viaje")
        provincia = _row_get(row, "provincia, localidad", "provincia/localidad", "provincia_localidad")
        observaciones = _row_get(row, "observaciones")
        extra_bits = []
        if cantidad_dias:
            extra_bits.append(f"Cantidad de días: {cantidad_dias}")
        if dias_viaje:
            extra_bits.append(f"Días de viaje: {dias_viaje}")
        if anio:
            extra_bits.append(f"Año licencia: {anio}")
        if provincia:
            extra_bits.append(f"Provincia/Localidad: {provincia}")
        if extra_bits and not observaciones:
            observaciones = " | ".join(extra_bits)
        elif extra_bits and observaciones:
            observaciones = f"{observaciones} | " + " | ".join(extra_bits)
        fields = [
            ("Fecha de solicitud", fecha_solicitud),
            ("Nombre", str(row.get("name") or "")),
            ("Apellido", str(row.get("apellido") or "")),
            ("CUIL/DNI", _row_get(row, "dni", "cuil")),
            ("Artículo solicitado", solicito),
            ("Desde", desde),
            ("Hasta / Reintegro", hasta),
            ("Cantidad de días", cantidad_dias),
            ("Año de licencia", anio),
            ("Observaciones", observaciones),
            ("Legajo", str(row.get("legajo") or "")),
            ("Email", str(row.get("email") or "")),
        ]
    elif form_key in ("81_inciso_d", "81_inciso_f"):
        fields = [
            ("Legajo", str(row.get("legajo") or "")),
            ("Fecha solicitud", str(row.get("fecha_solicitud_permiso") or row.get("fecha_solicitud") or "")),
            ("Fecha permiso/inasistencia", str(row.get("fecha_solicitud_para_el_dia") or row.get("fecha_solicitud_permiso") or "")),
            ("Motivos", str(row.get("motivos") or "")),
            ("Nombre", str(row.get("name") or "")),
            ("Apellido", str(row.get("apellido") or "")),
            ("Email", str(row.get("email") or "")),
        ]
    else:
        fields = [(k, str(v or "")) for k, v in row.items() if k not in ("pdf_drive_id", "sheet_row_number")]
    return _format_pdf_fields(fields)


def regenerate_pdf_bytes(
    sheet_service,
    sheet_name: str,
    sheet_row_number: int,
    *,
    show_aprobado: bool = True,
) -> bytes:
    form_key = SHEET_NAME_TO_FORM.get(sheet_name)
    if not form_key:
        raise RuntimeError(f"Hoja no soportada para regenerar PDF: {sheet_name}")
    config = FORM_CONFIG[form_key]
    result = sheet_service.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID,
        range=f"{config['sheet']}!A{sheet_row_number}:Z{sheet_row_number}",
    ).execute()
    values = result.get("values") or []
    if not values:
        raise RuntimeError("No se encontró la fila en Google Sheets.")
    header_result = sheet_service.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID,
        range=f"{config['sheet']}!A1:Z1",
    ).execute()
    headers = header_result.get("values", [[]])[0]
    row_values = values[0]
    row = {
        headers[i]: (row_values[i] if i < len(row_values) else "")
        for i in range(len(headers))
    }
    image_bytes = load_attachment_bytes(row.get("certificado_adjunto"))
    fields = [("ID", str(row.get("id") or "")), *_pdf_fields_from_row(form_key, row)]
    title = config["pdf_title"] if show_aprobado else f"Comprobante - {FORM_LABELS.get(form_key, form_key)}"
    pdf_bytes = build_authorization_pdf(
        title=title,
        fields=fields,
        attachment_image=image_bytes,
        show_aprobado=show_aprobado,
    )
    # Cache local solo para comprobantes (sin APROBADO). La autorización se regenera siempre.
    if not show_aprobado:
        ensure_storage()
        row_id = str(row.get("id") or "").strip()
        if row_id:
            local_pdf_path(form_key, row_id).write_bytes(pdf_bytes)
    return pdf_bytes


def get_pdf_bytes_for_send(sheet_service, pdf_drive_id: str | None, sheet_name: str, sheet_row_number: int) -> bytes:
    # Desde el tablero siempre se regenera CON sello APROBADO.
    del pdf_drive_id
    return regenerate_pdf_bytes(sheet_service, sheet_name, sheet_row_number, show_aprobado=True)


def find_sheet_row_number_by_id(sheet_service, form_key: str, record_id: str) -> int | None:
    row = get_sheet_row_by_id(sheet_service, form_key, record_id)
    return int(row["sheet_row_number"]) if row else None


def get_sheet_row_by_id(sheet_service, form_key: str, record_id: str) -> dict[str, Any] | None:
    config = FORM_CONFIG.get(form_key)
    if not config or sheet_service is None:
        return None
    result = sheet_service.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID,
        range=config["range"],
    ).execute()
    values = result.get("values") or []
    if len(values) < 2:
        return None
    headers = [str(h).strip() for h in values[0]]
    headers_l = [h.lower() for h in headers]
    try:
        id_idx = headers_l.index("id")
    except ValueError:
        return None
    target = str(record_id).strip()
    for offset, row_values in enumerate(values[1:]):
        cell = row_values[id_idx] if id_idx < len(row_values) else ""
        if str(cell).strip() != target:
            continue
        row = {
            headers[i]: (row_values[i] if i < len(row_values) else "")
            for i in range(len(headers))
        }
        row["sheet_row_number"] = offset + 2
        return row
    return None


def get_or_build_pdf_by_id(sheet_service, form_key: str, record_id: str, *, show_aprobado: bool = True) -> bytes:
    path = local_pdf_path(form_key, str(record_id))
    # Comprobante en disco solo si pedimos sin APROBADO; con APROBADO siempre regeneramos fresco.
    if not show_aprobado and path.exists():
        return path.read_bytes()
    config = FORM_CONFIG.get(form_key)
    if not config:
        raise FileNotFoundError(f"Formulario desconocido: {form_key}")
    row_number = find_sheet_row_number_by_id(sheet_service, form_key, record_id)
    if not row_number:
        raise FileNotFoundError(f"No se encontró el registro id={record_id}")
    return regenerate_pdf_bytes(
        sheet_service,
        config["sheet"],
        row_number,
        show_aprobado=show_aprobado,
    )


def _send_resend_email(
    *,
    to: str | list[str],
    subject: str,
    html: str,
    pdf_bytes: bytes | None = None,
    filename: str = "comprobante.pdf",
) -> None:
    api_key = os.getenv("RESEND_API_KEY")
    from_email = os.getenv("RESEND_FROM_EMAIL")
    if not api_key or not from_email:
        print("NOTIFY: faltan RESEND_API_KEY o RESEND_FROM_EMAIL; no se envía correo.")
        return
    resend.api_key = api_key
    payload: dict[str, Any] = {
        "from": from_email,
        "to": to if isinstance(to, list) else [to],
        "subject": subject,
        "html": html,
    }
    if pdf_bytes:
        payload["attachments"] = [
            {
                "filename": filename,
                "content": base64.b64encode(pdf_bytes).decode("utf-8"),
            }
        ]
    result = resend.Emails.send(payload)
    email_id = result.get("id") if isinstance(result, dict) else None
    print(f"NOTIFY: email enviado a {to} id={email_id}")


def notify_form_submission(
    *,
    form_key: str,
    new_id: str,
    recipient_email: str,
    person_name: str,
    pdf_comprobante: bytes,
) -> None:
    label = FORM_LABELS.get(form_key, form_key)
    board = ADMIN_BOARD_URL

    # 1) Comprobante al usuario que cargó (SIN APROBADO)
    user_html = f"""
    <p>Hola {person_name or ''},</p>
    <p>Recibimos correctamente tu formulario de <strong>{label}</strong> (ID {new_id}).</p>
    <p>Adjuntamos un <strong>comprobante PDF</strong> con los datos que completaste.
    Este comprobante <strong>no es una autorización</strong>: solo confirma que tu solicitud fue cargada.</p>
    <p>El área de Recursos Humanos revisará tu pedido. Si corresponde, te enviarán la autorización oficial
    (ese documento sí lleva sello APROBADO).</p>
    <p>Saludos,<br/>Comisión de Fomento Villa Traful — Recursos Humanos</p>
    """
    try:
        _send_resend_email(
            to=recipient_email,
            subject=f"Comprobante de carga — {label} (ID {new_id})",
            html=user_html,
            pdf_bytes=pdf_comprobante,
            filename=build_pdf_filename(
                form_key,
                person_name,
                aprobado=False,
                record_id=new_id,
            ),
        )
    except Exception as exc:
        print(f"NOTIFY: error enviando comprobante al usuario: {exc}")

    # 2) Aviso a administración
    if not ADMIN_NOTIFY_EMAILS:
        return
    admin_html = f"""
    <p>Usted recibió un formulario de <strong>{label}</strong> para revisar.</p>
    <p><strong>ID:</strong> {new_id}<br/>
    <strong>Solicitante:</strong> {person_name or '-'}<br/>
    <strong>Email:</strong> {recipient_email}</p>
    <p>Ingrese al tablero de Recursos Humanos para ver los datos y, si corresponde,
    enviar la autorización con sello APROBADO:</p>
    <p><a href="{board}">{board}</a></p>
    <p>Saludos,<br/>Sistema RRHH Traful</p>
    """
    try:
        _send_resend_email(
            to=ADMIN_NOTIFY_EMAILS,
            subject=f"Nuevo formulario para revisar — {label} (ID {new_id})",
            html=admin_html,
            pdf_bytes=pdf_comprobante,
            filename=build_pdf_filename(
                form_key,
                person_name,
                aprobado=False,
                record_id=new_id,
            ),
        )
    except Exception as exc:
        print(f"NOTIFY: error enviando aviso a administración: {exc}")


def _next_numeric_id(sheet_service, range_name: str, id_header: str = "id") -> str:
    result = sheet_service.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID,
        range=range_name,
    ).execute()
    values = result.get("values", [])
    if not values:
        return "1"
    headers = [str(h).strip().lower() for h in values[0]]
    try:
        id_idx = headers.index(id_header.lower())
    except ValueError:
        return str(len(values))

    max_id = 0
    for row in values[1:]:
        if id_idx >= len(row):
            continue
        raw = str(row[id_idx]).strip()
        if raw.isdigit():
            max_id = max(max_id, int(raw))
    return str(max_id + 1)


def submit_form(
    *,
    form_key: str,
    sheet_service,
    drive_service=None,
    row_data: dict[str, Any],
    pdf_fields: list[tuple[str, str]],
    attachment: tuple[bytes | None, str | None, str | None] = (None, None, None),
    public_base_url: str = "http://127.0.0.1:8000",
) -> dict[str, Any]:
    del drive_service  # se mantiene por compatibilidad; PDFs nuevos van a storage local
    if sheet_service is None:
        raise HTTPException(status_code=503, detail="Servicio de Google Sheets no inicializado.")

    config = FORM_CONFIG.get(form_key)
    if not config:
        raise HTTPException(status_code=400, detail=f"Formulario desconocido: {form_key}")

    ensure_storage()
    new_id = _next_numeric_id(sheet_service, config["range"])
    row_data = {**row_data, "id": new_id}

    attachment_bytes, attachment_name, attachment_mime = attachment
    attachment_url = ""
    image_for_pdf = None
    if attachment_bytes:
        ext = Path(attachment_name or "").suffix or mimetypes.guess_extension(attachment_mime or "") or ""
        mime = (attachment_mime or "").lower()
        is_image = mime.startswith("image/") or ext.lower() in {".jpg", ".jpeg", ".png", ".gif", ".webp"}
        # Siempre persistimos en disco local (rápido mientras el dyno vive)
        attach_name = f"{new_id}_{_safe_filename(Path(attachment_name or 'adjunto').stem)}{ext or '.jpg'}"
        attach_path = ATTACH_ROOT / form_key / attach_name
        attach_path.write_bytes(attachment_bytes)
        attachment_url = f"{public_base_url.rstrip('/')}/files/adjuntos/{form_key}/{attach_name}"

        if is_image and "certificado_adjunto" in config["headers"]:
            # Persistencia real en Google Sheets (sobrevive redeploy)
            data_uri, compressed = compress_image_for_sheet(attachment_bytes)
            row_data["certificado_adjunto"] = data_uri
            image_for_pdf = compressed
            attachment_url = data_uri
        elif "certificado_adjunto" in config["headers"]:
            row_data["certificado_adjunto"] = attachment_url

    # Comprobante de carga: SIN sello APROBADO (el APROBADO solo sale desde el tablero).
    comprobante_title = f"Comprobante - {FORM_LABELS.get(form_key, form_key)}"
    pdf_bytes = build_authorization_pdf(
        title=comprobante_title,
        fields=[("ID", new_id), *_format_pdf_fields(list(pdf_fields))],
        attachment_image=image_for_pdf,
        attachment_url=None if image_for_pdf else (attachment_url or None),
        show_aprobado=False,
    )
    pdf_path = local_pdf_path(form_key, new_id)
    pdf_path.write_bytes(pdf_bytes)

    ordered_row = [str(row_data.get(header, "") or "") for header in config["headers"]]
    sheet_service.spreadsheets().values().append(
        spreadsheetId=SPREADSHEET_ID,
        range=f"{config['sheet']}!A:Z",
        valueInputOption="USER_ENTERED",
        insertDataOption="INSERT_ROWS",
        body={"values": [ordered_row]},
    ).execute()

    person_name = f"{row_data.get('name', '')} {row_data.get('apellido', '')}".strip()
    recipient_email = str(row_data.get("email") or "").strip()
    if recipient_email:
        notify_form_submission(
            form_key=form_key,
            new_id=new_id,
            recipient_email=recipient_email,
            person_name=person_name,
            pdf_comprobante=pdf_bytes,
        )

    return {
        "ok": True,
        "id": new_id,
        "pdf_drive_id": local_pdf_token(form_key, new_id),
        "pdf_url": f"{public_base_url.rstrip('/')}/files/pdfs/{form_key}/{new_id}.pdf",
        "message": "Formulario enviado correctamente. Se envió el comprobante por email.",
    }
