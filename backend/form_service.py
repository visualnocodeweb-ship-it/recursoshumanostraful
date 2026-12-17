"""Alta de formularios RRHH: Google Sheets + PDF (sin WordPress/n8n)."""

from __future__ import annotations

import base64
import io
import mimetypes
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from fastapi import HTTPException, UploadFile
from PIL import Image

from pdf_builder import build_authorization_pdf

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
        "range": "licencia!A1:L",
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
    """Si no hay Drive ni archivo local, permite regenerar PDFs de ids numéricos."""
    if not sheet_id_value:
        return None
    value = str(sheet_id_value).strip()
    if value.isdigit():
        return local_pdf_token(form_key, value)
    return None


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return cleaned or "adjunto"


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


def _pdf_fields_from_row(form_key: str, row: dict[str, Any]) -> list[tuple[str, str]]:
    if form_key == "certificado_medico":
        return [
            ("Nombre", str(row.get("name") or "")),
            ("Apellido", str(row.get("apellido") or "")),
            ("Fecha de emisión", str(row.get("fecha de emision") or "")),
            ("Días de reposo", str(row.get("cantidad de dias de reposo") or "")),
            ("Legajo", str(row.get("legajo") or "")),
            ("Diagnóstico", str(row.get("diagnostico") or "")),
            ("Email", str(row.get("email") or "")),
        ]
    if form_key == "licencia":
        return [
            ("Fecha", str(row.get("fecha") or "")),
            ("Nombre", str(row.get("name") or "")),
            ("Apellido", str(row.get("apellido") or "")),
            ("CUIL/DNI", str(row.get("dni") or "")),
            ("Solicito", str(row.get("solicito") or "")),
            ("Desde", str(row.get("desde") or "")),
            ("Hasta", str(row.get("hasta") or "")),
            ("Observaciones", str(row.get("observaciones") or "")),
            ("Legajo", str(row.get("legajo") or "")),
            ("Email", str(row.get("email") or "")),
        ]
    if form_key in ("81_inciso_d", "81_inciso_f"):
        return [
            ("Legajo", str(row.get("legajo") or "")),
            ("Fecha solicitud", str(row.get("fecha_solicitud_permiso") or row.get("fecha_solicitud") or "")),
            ("Fecha permiso/inasistencia", str(row.get("fecha_solicitud_para_el_dia") or row.get("fecha_solicitud_permiso") or "")),
            ("Motivos", str(row.get("motivos") or "")),
            ("Nombre", str(row.get("name") or "")),
            ("Apellido", str(row.get("apellido") or "")),
            ("Email", str(row.get("email") or "")),
        ]
    return [(k, str(v or "")) for k, v in row.items() if k not in ("pdf_drive_id", "sheet_row_number")]


def regenerate_pdf_bytes(sheet_service, sheet_name: str, sheet_row_number: int) -> bytes:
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
    pdf_bytes = build_authorization_pdf(
        title=config["pdf_title"],
        fields=fields,
        attachment_image=image_bytes,
    )
    # Cache local si el disco existe
    ensure_storage()
    row_id = str(row.get("id") or "").strip()
    if row_id:
        local_pdf_path(form_key, row_id).write_bytes(pdf_bytes)
    return pdf_bytes


def get_pdf_bytes_for_send(sheet_service, pdf_drive_id: str | None, sheet_name: str, sheet_row_number: int) -> bytes:
    if pdf_drive_id and str(pdf_drive_id).startswith("local:"):
        try:
            return resolve_local_pdf_bytes(pdf_drive_id)
        except FileNotFoundError:
            return regenerate_pdf_bytes(sheet_service, sheet_name, sheet_row_number)
    if not pdf_drive_id:
        return regenerate_pdf_bytes(sheet_service, sheet_name, sheet_row_number)
    raise RuntimeError("PDF de Drive debe resolverse en main.py")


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

    pdf_bytes = build_authorization_pdf(
        title=config["pdf_title"],
        fields=[("ID", new_id), *pdf_fields],
        attachment_image=image_for_pdf,
        attachment_url=None if image_for_pdf else (attachment_url or None),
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

    return {
        "ok": True,
        "id": new_id,
        "pdf_drive_id": local_pdf_token(form_key, new_id),
        "pdf_url": f"{public_base_url.rstrip('/')}/files/pdfs/{form_key}/{new_id}.pdf",
        "message": "Formulario enviado correctamente. Se generó el PDF de autorización.",
    }
