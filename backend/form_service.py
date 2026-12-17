"""Alta de formularios RRHH: Google Sheets + PDF local (sin WordPress/n8n)."""

from __future__ import annotations

import io
import mimetypes
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile

from pdf_builder import build_authorization_pdf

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
    if not sheet_id_value:
        return None
    path = local_pdf_path(form_key, str(sheet_id_value).strip())
    if path.exists():
        return local_pdf_token(form_key, str(sheet_id_value).strip())
    return None


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return cleaned or "adjunto"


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
        attach_name = f"{new_id}_{_safe_filename(Path(attachment_name or 'adjunto').stem)}{ext}"
        attach_path = ATTACH_ROOT / form_key / attach_name
        attach_path.write_bytes(attachment_bytes)
        attachment_url = f"{public_base_url.rstrip('/')}/files/adjuntos/{form_key}/{attach_name}"
        if "certificado_adjunto" in config["headers"]:
            row_data["certificado_adjunto"] = attachment_url
        mime = (attachment_mime or "").lower()
        if mime.startswith("image/") or ext.lower() in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
            image_for_pdf = attachment_bytes

    pdf_bytes = build_authorization_pdf(
        title=config["pdf_title"],
        fields=[("ID", new_id), *pdf_fields],
        attachment_image=image_for_pdf,
        attachment_url=attachment_url or None,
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
