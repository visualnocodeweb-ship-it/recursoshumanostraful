
# ... (Previous code remains unchanged until imports)

import asyncio
import os
import json
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
from fastapi.responses import RedirectResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from google.oauth2 import service_account
from googleapiclient.discovery import build
from pydantic import BaseModel
import resend
import base64

from fastapi.staticfiles import StaticFiles

from form_service import (
    PDF_ROOT,
    ATTACH_ROOT,
    FORM_CONFIG,
    SHEET_NAME_TO_FORM,
    build_pdf_filename,
    ensure_storage,
    fallback_local_pdf_token,
    find_local_pdf_token,
    format_display_date,
    get_or_build_pdf_by_id,
    get_pdf_bytes_for_send,
    get_sheet_row_by_id,
    now_stamp,
    regenerate_pdf_bytes,
    submit_form,
)


# Global definitions to prevent NameError
sheet_service = None
drive_service = None

app = FastAPI()

ensure_storage()
# /files/pdfs ya no usa StaticFiles: en Render el disco se borra y devolvía página en blanco.
# El endpoint dinámico regenera el PDF. Adjuntos sí quedan en static mientras el dyno viva.
app.mount("/files/adjuntos", StaticFiles(directory=str(ATTACH_ROOT)), name="adjuntos")


def find_pdf_drive_id(pdf_name_from_sheet: str | None, pdf_name_to_id_map: dict) -> str | None:
    """Busca el ID de Drive para un PDF dado su nombre, con coincidencia flexible."""
    if not pdf_name_from_sheet:
        return None
    
    lookup_name_with_ext = f"{pdf_name_from_sheet}.pdf".lower()
    lookup_name_as_is = f"{pdf_name_from_sheet}".lower()
    
    # Búsqueda exacta
    if lookup_name_with_ext in pdf_name_to_id_map:
        return pdf_name_to_id_map[lookup_name_with_ext]
    if lookup_name_as_is in pdf_name_to_id_map:
        return pdf_name_to_id_map[lookup_name_as_is]
    
    # Búsqueda parcial: el nombre de la hoja está contenido en el nombre del archivo
    for filename, file_id in pdf_name_to_id_map.items():
        if lookup_name_as_is in filename:
            return file_id
    
    return None


def resolve_pdf_ref(form_key: str, pdf_name_from_sheet: str | None, pdf_name_to_id_map: dict) -> str | None:
    """Siempre preferir token regenerable: Drive suele ser privado/roto y Render borra /files."""
    del pdf_name_to_id_map  # se mantiene por compatibilidad con callers
    regenerable = fallback_local_pdf_token(form_key, pdf_name_from_sheet)
    if regenerable:
        return regenerable
    local_token = find_local_pdf_token(form_key, pdf_name_from_sheet)
    if local_token:
        return local_token
    return None





# Configurar CORS para permitir que tu frontend de React se conecte
origins = [
    "http://localhost",
    "http://localhost:3000",
    "https://frontend-hxrk.onrender.com",
    "https://recursos-humanos-traful-ultimo.onrender.com",
    "https://traful-frontend-docker.onrender.com",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuración de Google Sheets y Google Drive API
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive'
]
SERVICE_ACCOUNT_FILE = os.path.join(os.path.dirname(__file__), 'service_account.json')

# --- Autenticación Google Sheets y Google Drive ---
try:
    with open(SERVICE_ACCOUNT_FILE, 'r', encoding='utf-8') as f:
        service_account_data = json.load(f)

    service_account_data['private_key'] = service_account_data['private_key'].replace('\\n', '\n')

    creds = service_account.Credentials.from_service_account_info(service_account_data, scopes=SCOPES)
    
except Exception as e:
    print(f"ERROR CRÍTICO: Fallo en la inicialización de credenciales de Google: {e}")
    creds = None

# Inicializar servicios de Google Sheets y Google Drive
if creds:
    sheet_service = build('sheets', 'v4', credentials=creds)
    drive_service = build('drive', 'v3', credentials=creds)
    print("DEBUG: Google Services initialized successfully.")
else:
    sheet_service = None
    drive_service = None
    print("DEBUG: CREDENTIALS FAILED - Services set to None.")

# Resend API Configuration
RESEND_API_KEY = os.getenv("RESEND_API_KEY")
RESEND_FROM_EMAIL = os.getenv("RESEND_FROM_EMAIL")
if RESEND_API_KEY:
    resend.api_key = RESEND_API_KEY

# Envío automático solo de certificados médicos.
# La primera vez guarda la última fila ya existente y no la reenvía.
SPREADSHEET_ID = "1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA"
CERTIFICADO_SHEET = "certificado_medico"
CERTIFICADO_RANGE = "certificado_medico!A1:J"
CERTIFICADO_DRIVE_FOLDER_ID = "1-VzmLOGyhuWp9d26VcxOdI1JL8q7c5bG"
CERTIFICADO_STATUS_COLUMN = "J"
CERTIFICADO_STATUS_INDEX = 9
AUTO_SEND_STATE_RANGE = "auto_envio_certificados!A1"
AUTO_SEND_ENABLED = os.getenv("AUTO_SEND_CERTIFICADOS", "true").strip().lower() in ("1", "true", "yes", "si", "sí")
AUTO_SEND_INTERVAL_SECONDS = int(os.getenv("AUTO_SEND_INTERVAL_SECONDS", "180"))
CERTIFICADO_DESTINO_EMAILS = [
    email.strip()
    for email in os.getenv(
        "CERTIFICADO_DESTINO_EMAIL",
        "saludocupacional.as@gmail.com,adm.comisiondefomentovt30@gmail.com",
    ).split(",")
    if email.strip()
]


def _header_index(headers: list, options: tuple[str, ...]) -> int | None:
    lowered = [str(header).strip().lower() for header in headers]
    for option in options:
        if option in lowered:
            return lowered.index(option)
    return None


def _cell(row_values: list, index: int | None) -> str:
    if index is None or index >= len(row_values) or row_values[index] is None:
        return ""
    return str(row_values[index]).strip()


def list_pdfs_in_folder(folder_id: str) -> dict:
    """Lista todos los PDF de una carpeta, recorriendo las páginas de Drive."""
    pdf_name_to_id_map = {}
    page_token = None
    while True:
        response = drive_service.files().list(
            q=f"'{folder_id}' in parents and mimeType = 'application/pdf' and trashed = false",
            spaces="drive",
            fields="nextPageToken, files(id, name)",
            pageSize=1000,
            pageToken=page_token,
        ).execute()
        for file in response.get("files", []):
            pdf_name_to_id_map[file["name"].lower()] = file["id"]
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return pdf_name_to_id_map


def deliver_pdf_email(
    pdf_drive_id: str,
    recipient_email: str | list[str],
    subject: str,
    body_text: str,
    filename: str,
    sheet_row_number: int,
    sheet_name: str,
    update_column_letter: str,
) -> str:
    """Descarga el PDF (Drive o storage local), lo envía con Resend y marca la fila como Enviado."""
    if not RESEND_API_KEY or not RESEND_FROM_EMAIL:
        raise RuntimeError("Faltan RESEND_API_KEY o RESEND_FROM_EMAIL.")
    if sheet_service is None:
        raise RuntimeError("Google Sheets no está inicializado.")

    if str(pdf_drive_id).startswith("local:") or not pdf_drive_id:
        file_content = get_pdf_bytes_for_send(
            sheet_service,
            pdf_drive_id,
            sheet_name,
            sheet_row_number,
        )
    else:
        if drive_service is None:
            raise RuntimeError("Google Drive no está inicializado.")
        try:
            file_content = drive_service.files().get_media(fileId=pdf_drive_id).execute()
        except Exception:
            # Si el PDF de Drive no está, regeneramos desde la fila
            file_content = regenerate_pdf_bytes(sheet_service, sheet_name, sheet_row_number)

    form_key = SHEET_NAME_TO_FORM.get(sheet_name, sheet_name)
    try:
        row_result = sheet_service.spreadsheets().values().get(
            spreadsheetId="1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA",
            range=f"{sheet_name}!A{sheet_row_number}:Z{sheet_row_number}",
        ).execute()
        header_result = sheet_service.spreadsheets().values().get(
            spreadsheetId="1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA",
            range=f"{sheet_name}!A1:Z1",
        ).execute()
        headers = header_result.get("values", [[]])[0]
        row_values = (row_result.get("values") or [[]])[0]
        row_map = {
            headers[i]: (row_values[i] if i < len(row_values) else "")
            for i in range(len(headers))
        }
        filename = build_pdf_filename(
            form_key,
            row_map.get("name") or row_map.get("nombre"),
            row_map.get("apellido"),
            aprobado=True,
            record_id=row_map.get("id"),
        )
    except Exception:
        # Si falla la lectura, usamos el filename que mandó el frontend
        pass

    encoded_file = base64.b64encode(file_content).decode("utf-8")

    email_result = resend.Emails.send({
        "from": RESEND_FROM_EMAIL,
        "to": recipient_email,
        "subject": subject,
        "html": "<p>" + body_text.replace("\n", "<br>") + "</p>",
        "attachments": [
            {
                "filename": filename,
                "content": encoded_file,
            }
        ],
    })

    if not email_result or not email_result.get("id"):
        raise RuntimeError("Respuesta inesperada de Resend.")

    sheet_service.spreadsheets().values().update(
        spreadsheetId=SPREADSHEET_ID,
        range=f"{sheet_name}!{update_column_letter}{sheet_row_number}",
        valueInputOption="USER_ENTERED",
        body={"values": [["Enviado"]]},
    ).execute()
    return email_result.get("id")


def _ensure_auto_send_sheet():
    metadata = sheet_service.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
    titles = [sheet["properties"]["title"] for sheet in metadata.get("sheets", [])]
    if "auto_envio_certificados" in titles:
        return
    sheet_service.spreadsheets().batchUpdate(
        spreadsheetId=SPREADSHEET_ID,
        body={"requests": [{"addSheet": {"properties": {"title": "auto_envio_certificados"}}}]},
    ).execute()


def _read_auto_send_cursor() -> int | None:
    try:
        result = sheet_service.spreadsheets().values().get(
            spreadsheetId=SPREADSHEET_ID,
            range=AUTO_SEND_STATE_RANGE,
        ).execute()
    except Exception:
        return None
    values = result.get("values", [])
    if not values or not values[0] or not str(values[0][0]).strip().isdigit():
        return None
    return int(str(values[0][0]).strip())


def _write_auto_send_cursor(row_number: int):
    _ensure_auto_send_sheet()
    sheet_service.spreadsheets().values().update(
        spreadsheetId=SPREADSHEET_ID,
        range=AUTO_SEND_STATE_RANGE,
        valueInputOption="RAW",
        body={"values": [[str(row_number)]]},
    ).execute()


def process_pending_certificados() -> dict:
    """Envía los certificados médicos nuevos que todavía no figuran como Enviado."""
    if not AUTO_SEND_ENABLED:
        print("AUTO: envío automático de certificados desactivado.")
        return {"status": "disabled"}
    if not RESEND_API_KEY or not RESEND_FROM_EMAIL:
        print("AUTO: no se envía nada porque faltan RESEND_API_KEY o RESEND_FROM_EMAIL.")
        return {"status": "missing_resend_config"}
    if sheet_service is None or drive_service is None:
        print("AUTO: Google Sheets o Drive no están inicializados.")
        return {"status": "google_unavailable"}

    sheet_result = sheet_service.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID,
        range=CERTIFICADO_RANGE,
    ).execute()
    sheet_values = sheet_result.get("values", [])
    if len(sheet_values) < 2:
        print("AUTO: la hoja certificado_medico no tiene filas para enviar.")
        return {"status": "empty"}

    headers = sheet_values[0]
    last_sheet_row = len(sheet_values)
    cursor = _read_auto_send_cursor()
    if cursor is None:
        _write_auto_send_cursor(last_sheet_row)
        print(
            "AUTO: primera ejecución. Se toma la fila "
            f"{last_sheet_row} como punto de partida. "
            "Los certificados ya cargados no se envían; los que se agreguen después, sí."
        )
        return {"status": "initialized", "cursor": last_sheet_row}

    name_index = _header_index(headers, ("nombre", "name"))
    surname_index = _header_index(headers, ("apellido", "surname"))
    email_index = _header_index(headers, ("email",))
    id_index = _header_index(headers, ("id",))
    pdf_name_to_id_map = list_pdfs_in_folder(CERTIFICADO_DRIVE_FOLDER_ID)

    sent = 0
    pending_pdf = 0
    errors = 0

    for offset, row_values in enumerate(sheet_values[1:]):
        sheet_row_number = offset + 2
        if sheet_row_number <= cursor:
            continue

        status = _cell(row_values, CERTIFICADO_STATUS_INDEX).lower()
        if status == "enviado":
            continue

        nombre = _cell(row_values, name_index)
        apellido = _cell(row_values, surname_index)
        email_empleado = _cell(row_values, email_index)
        pdf_drive_id = resolve_pdf_ref("certificado_medico", _cell(row_values, id_index), pdf_name_to_id_map)
        if not pdf_drive_id:
            pending_pdf += 1
            print(f"AUTO: fila {sheet_row_number} todavía no tiene PDF. Se reintenta.")
            continue

        persona = f"{nombre} {apellido}".strip() or "empleado"
        detalle_email = f"\nEmail del empleado: {email_empleado}" if email_empleado else ""
        try:
            deliver_pdf_email(
                pdf_drive_id=pdf_drive_id,
                recipient_email=CERTIFICADO_DESTINO_EMAILS,
                subject=f"Certificado médico de {persona}",
                body_text=(
                    "Ingresó un certificado médico en la hoja certificado_medico.\n\n"
                    f"Empleado: {persona}"
                    f"{detalle_email}\n\n"
                    "Se adjunta el PDF.\n\n"
                    "Saludos,\nRecursos Humanos Traful"
                ),
                filename=f"Certificado_{nombre}_{apellido}.pdf".replace(" ", "_"),
                sheet_row_number=sheet_row_number,
                sheet_name=CERTIFICADO_SHEET,
                update_column_letter=CERTIFICADO_STATUS_COLUMN,
            )
            sent += 1
            print(f"AUTO: certificado de la fila {sheet_row_number} enviado a {', '.join(CERTIFICADO_DESTINO_EMAILS)}.")
        except Exception as error:
            errors += 1
            print(f"AUTO: error al enviar la fila {sheet_row_number}: {error}")

    print(f"AUTO: ciclo terminado. enviados={sent} sin_pdf={pending_pdf} errores={errors}")
    return {"status": "ok", "sent": sent, "pending_pdf": pending_pdf, "errors": errors}


async def _auto_send_loop():
    await asyncio.sleep(20)
    while True:
        try:
            await asyncio.to_thread(process_pending_certificados)
        except Exception as error:
            print(f"AUTO: falló el ciclo de envío: {error}")
        await asyncio.sleep(AUTO_SEND_INTERVAL_SECONDS)


@app.on_event("startup")
async def start_certificado_auto_send():
    if not AUTO_SEND_ENABLED:
        print("AUTO: envío automático de certificados médicos apagado.")
        return
    asyncio.create_task(_auto_send_loop())
    print(f"AUTO: envío de certificados médicos activo, cada {AUTO_SEND_INTERVAL_SECONDS} segundos.")


# Pydantic model for the request body
class SendPdfEmailRequest(BaseModel):
    pdf_drive_id: str | None = None
    recipient_email: str
    subject: str = "Documento adjunto"
    body_text: str = "Adjunto el documento solicitado."
    filename: str = "document.pdf"
    sheet_row_number: int # Nuevo: número de fila en Google Sheet
    sheet_name: str # Nuevo: nombre de la hoja a actualizar (e.g., 'certificado_medico', 'licencia')
    update_column_letter: str # Nuevo: letra de la columna a actualizar (e.g., 'J', 'L')

# --- Lógica de Notificación Automática a Administradores (ELIMINADA) ---

# Función auxiliar (Conservada si se necesita, pero get_sheet_all_values era para la automatización)
# Se puede eliminar si no la usan otros endpoints.
# Check usage: It's used in initialize_db_with_existing_records and check_and_notify_admins.
# NOT used in other endpoints (get_sheet_data uses sheet_service directly).
# So we can remove get_sheet_all_values too.


# TEMPORARY TEST ENDPOINT TO DEBUG BASIC REACHABILITY
@app.get("/")
async def read_root_test():
    return {"message": "Test root endpoint reached successfully!"}


def _pdf_response(form_key: str, record_id: str, *, aprobado: bool = True) -> Response:
    if form_key not in FORM_CONFIG:
        raise HTTPException(status_code=404, detail="Formulario desconocido.")
    try:
        pdf_bytes = get_or_build_pdf_by_id(
            sheet_service,
            form_key,
            record_id,
            show_aprobado=aprobado,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"No se pudo generar el PDF: {exc}") from exc
    row = get_sheet_row_by_id(sheet_service, form_key, record_id) or {}
    filename = build_pdf_filename(
        form_key,
        row.get("name") or row.get("nombre"),
        row.get("apellido"),
        aprobado=aprobado,
        record_id=record_id,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@app.get("/forms/pdf/{form_key}/{record_id}")
async def get_form_pdf(form_key: str, record_id: str, aprobado: bool = True):
    """Sirve el PDF regenerándolo si el archivo local ya no existe (Render)."""
    return _pdf_response(form_key, record_id, aprobado=aprobado)


@app.get("/files/pdfs/{form_key}/{filename}")
async def legacy_files_pdf(form_key: str, filename: str, aprobado: bool = True):
    """Compatibilidad con links viejos /files/pdfs/... que antes quedaban en blanco."""
    record_id = filename[:-4] if filename.lower().endswith(".pdf") else filename
    return _pdf_response(form_key, record_id, aprobado=aprobado)

@app.post("/forms/certificado-medico")
async def submit_certificado_medico(
    request: Request,
    name: str = Form(...),
    apellido: str = Form(...),
    fecha_emision: str = Form(...),
    cantidad_dias_reposo: str = Form(...),
    legajo: str = Form(...),
    diagnostico: str = Form(""),
    email: str = Form(...),
    certificado_adjunto: UploadFile | None = File(None),
):
    attachment = await _read_upload_helper(certificado_adjunto)
    row = {
        "name": name.strip(),
        "apellido": apellido.strip(),
        "fecha de emision": fecha_emision.strip(),
        "cantidad de dias de reposo": cantidad_dias_reposo.strip(),
        "certificado_adjunto": "",
        "email": email.strip(),
        "legajo": legajo.strip(),
        "Hora_carga_certificado": now_stamp(),
        "diagnostico": diagnostico.strip(),
    }
    pdf_fields = [
        ("Nombre", name),
        ("Apellido", apellido),
        ("Fecha de emisión", fecha_emision),
        ("Días de reposo", cantidad_dias_reposo),
        ("Legajo", legajo),
        ("Diagnóstico", diagnostico),
        ("Email", email),
    ]
    return submit_form(
        form_key="certificado_medico",
        sheet_service=sheet_service,
        drive_service=drive_service,
        row_data=row,
        pdf_fields=pdf_fields,
        attachment=attachment,
        public_base_url=str(request.base_url).rstrip("/"),
    )


@app.post("/forms/licencia")
async def submit_licencia(
    request: Request,
    fecha: str = Form(...),
    name: str = Form(...),
    apellido: str = Form(...),
    cuil: str = Form(""),
    articulo_solicitado: str = Form(""),
    cantidad_dias: str = Form(""),
    desde: str = Form(""),
    dias_viaje: str = Form(""),
    cantidad_dias_viaje: str = Form(""),
    anio_licencia: str = Form(""),
    provincia_localidad: str = Form(""),
    reintegro_laboral: str = Form(""),
    legajo: str = Form(...),
    email: str = Form(...),
):
    observaciones_parts = []
    if cantidad_dias:
        observaciones_parts.append(f"Cantidad de días: {cantidad_dias}")
    if dias_viaje:
        observaciones_parts.append(f"Días de viaje: {dias_viaje}")
    if cantidad_dias_viaje:
        observaciones_parts.append(f"Cantidad días viaje: {cantidad_dias_viaje}")
    if anio_licencia:
        observaciones_parts.append(f"Año licencia: {anio_licencia}")
    if provincia_localidad:
        observaciones_parts.append(f"Provincia/Localidad: {provincia_localidad}")

    row = {
        "fecha": fecha.strip(),
        "name": name.strip(),
        "apellido": apellido.strip(),
        "legajo": legajo.strip(),
        "dni": cuil.strip(),
        "solicito": articulo_solicitado.strip(),
        "desde": desde.strip(),
        "hasta": reintegro_laboral.strip(),
        "observaciones": " | ".join(observaciones_parts),
        "email": email.strip(),
        "hora_creado_formulario": now_stamp(),
    }
    pdf_fields = [
        ("Fecha de solicitud", format_display_date(fecha)),
        ("Nombre", name),
        ("Apellido", apellido),
        ("CUIL", cuil),
        ("Artículo solicitado", articulo_solicitado),
        ("Cantidad de días", cantidad_dias),
        ("Desde", format_display_date(desde)),
        ("Hasta / Reintegro", format_display_date(reintegro_laboral)),
        ("Año de licencia", anio_licencia),
        ("Legajo", legajo),
        ("Email", email),
        ("Observaciones", row["observaciones"]),
    ]
    return submit_form(
        form_key="licencia",
        sheet_service=sheet_service,
        drive_service=drive_service,
        row_data=row,
        pdf_fields=pdf_fields,
        public_base_url=str(request.base_url).rstrip("/"),
    )


@app.post("/forms/81-inciso-d")
async def submit_81_inciso_d(
    request: Request,
    legajo: str = Form(...),
    fecha_solicitud_permiso: str = Form(...),
    fecha_solicitud_para_el_dia: str = Form(...),
    motivos: str = Form(...),
    name: str = Form(...),
    apellido: str = Form(...),
    email: str = Form(...),
):
    row = {
        "legajo": legajo.strip(),
        "fecha_solicitud_permiso": fecha_solicitud_permiso.strip(),
        "fecha_solicitud_para_el_dia": fecha_solicitud_para_el_dia.strip(),
        "motivos": motivos.strip(),
        "name": name.strip(),
        "apellido": apellido.strip(),
        "email": email.strip(),
        "hora_envio": now_stamp(),
        "Envio": "",
    }
    pdf_fields = [
        ("Legajo", legajo),
        ("Fecha solicitud", fecha_solicitud_permiso),
        ("Fecha inasistencia", fecha_solicitud_para_el_dia),
        ("Motivos", motivos),
        ("Nombre", name),
        ("Apellido", apellido),
        ("Email", email),
    ]
    return submit_form(
        form_key="81_inciso_d",
        sheet_service=sheet_service,
        drive_service=drive_service,
        row_data=row,
        pdf_fields=pdf_fields,
        public_base_url=str(request.base_url).rstrip("/"),
    )


@app.post("/forms/81-inciso-f")
async def submit_81_inciso_f(
    request: Request,
    legajo: str = Form(...),
    fecha_solicitud: str = Form(...),
    fecha_solicitud_permiso: str = Form(...),
    motivos: str = Form(...),
    name: str = Form(...),
    apellido: str = Form(...),
    email: str = Form(...),
):
    row = {
        "legajo": legajo.strip(),
        "fecha_solicitud": fecha_solicitud.strip(),
        "fecha_solicitud_permiso": fecha_solicitud_permiso.strip(),
        "motivos": motivos.strip(),
        "name": name.strip(),
        "apellido": apellido.strip(),
        "email": email.strip(),
        "hora_de_envio": now_stamp(),
        "Envio": "",
    }
    pdf_fields = [
        ("Legajo", legajo),
        ("Fecha solicitud", fecha_solicitud),
        ("Fecha permiso", fecha_solicitud_permiso),
        ("Motivos", motivos),
        ("Nombre", name),
        ("Apellido", apellido),
        ("Email", email),
    ]
    return submit_form(
        form_key="81_inciso_f",
        sheet_service=sheet_service,
        drive_service=drive_service,
        row_data=row,
        pdf_fields=pdf_fields,
        public_base_url=str(request.base_url).rstrip("/"),
    )


async def _read_upload_helper(file: UploadFile | None):
    if file is None or not file.filename:
        return None, None, None
    content = await file.read()
    if not content:
        return None, None, None
    return content, file.filename, file.content_type or "application/octet-stream"


@app.post("/send_pdf_email")
async def send_pdf_email(request: SendPdfEmailRequest):
    try:
        email_id = deliver_pdf_email(
            pdf_drive_id=request.pdf_drive_id,
            recipient_email=request.recipient_email,
            subject=request.subject,
            body_text=request.body_text,
            filename=request.filename,
            sheet_row_number=request.sheet_row_number,
            sheet_name=request.sheet_name,
            update_column_letter=request.update_column_letter,
        )
        return {"message": "Email enviado con éxito y hoja actualizada!", "email_id": email_id}
    except Exception as e:
        print(f"ERROR: Fallo al enviar el email: {e}")
        raise HTTPException(status_code=500, detail=f"Error al enviar el email: {str(e)}")


@app.get("/pdf/{file_id}")
async def get_pdf_link(file_id: str):
    """
    Redirige al enlace de visualización de un PDF en Google Drive dado su ID.
    """
    try:
        file_metadata = drive_service.files().get(fileId=file_id, fields='webViewLink').execute()
        web_view_link = file_metadata.get('webViewLink')

        if not web_view_link:
            raise HTTPException(status_code=404, detail="No se encontró un enlace de visualización para el archivo PDF o el archivo no es accesible.")
        
        return RedirectResponse(url=web_view_link, status_code=303)
    except Exception as e:
        print(f"ERROR: Fallo al obtener el enlace del PDF de Google Drive para {file_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error al acceder al PDF: {e}. Asegúrate de que el ID es válido y tienes permisos de acceso.")

@app.get("/sheets/data")
async def get_sheet_data(request: Request):
    """
    Lee datos de una hoja de cálculo de Google y añade IDs de archivos de Google Drive para PDFs
    de forma eficiente.
    """
    # Los valores para spreadsheet_id y range_name se pueden pasar como query params
    # o usar estos valores por defecto.
    spreadsheet_id = request.query_params.get("spreadsheet_id", "1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA")
    range_name = request.query_params.get("range_name", "certificado_medico!A1:J")
    form_key = "certificado_medico"
    
    DRIVE_FOLDER_ID = "1-VzmLOGyhuWp9d26VcxOdI1JL8q7c5bG"

    try:
        # 1. Obtener todos los archivos de la carpeta de Google Drive de una sola vez
        query = f"'{DRIVE_FOLDER_ID}' in parents and mimeType = 'application/pdf' and trashed = false"
        drive_response = drive_service.files().list(
            q=query,
            spaces='drive',
            fields='files(id, name)'
        ).execute()
        
        drive_files = drive_response.get('files', [])
        
        # 2. Crear un mapa en memoria (diccionario) para búsqueda rápida: { 'nombre_del_archivo.pdf': 'id_del_archivo' }
        # Se normaliza el nombre a minúsculas para evitar problemas de mayúsculas/minúsculas.
        pdf_name_to_id_map = {file['name'].lower(): file['id'] for file in drive_files}

        # 3. Obtener los datos de la hoja de cálculo
        sheet_result = sheet_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range=range_name).execute()
        
        sheet_values = sheet_result.get('values', [])

        if not sheet_values:
            return {"headers": [], "data": [], "message": "No se encontraron datos en la hoja de cálculo."}
        
        headers = sheet_values[0]
        # Encontrar el índice de la columna 'id' (insensible a mayúsculas)
        try:
            id_column_index = [h.lower() for h in headers].index('id')
        except ValueError:
            # Si no hay columna 'id', no podemos asociar PDFs. Devolver los datos tal cual.
            data_rows = [dict(zip(headers, row)) for row in sheet_values[1:]]
            return {"headers": headers, "data": data_rows}

        # 4. Procesar las filas de la hoja y enriquecer con el ID del PDF desde el mapa
        data_with_drive_ids = []
        for i, row_values in enumerate(sheet_values[1:]): # Start enumerate from 0 for sheet_values[1:]
            sheet_row_number = i + 2 # +1 for header row, +1 for 0-based enumerate
            row_dict = {}
            # Rellenar con None si la fila es más corta que los encabezados
            for j, header in enumerate(headers):
                row_dict[header] = row_values[j] if j < len(row_values) else None

            # Obtener el nombre del PDF de la columna 'id'
            pdf_name_from_sheet = row_values[id_column_index] if id_column_index < len(row_values) else None
            
            # Usar la función auxiliar para buscar el PDF
            pdf_drive_id = resolve_pdf_ref(form_key, pdf_name_from_sheet, pdf_name_to_id_map)
            
            row_dict['pdf_drive_id'] = pdf_drive_id
            row_dict['sheet_row_number'] = sheet_row_number # Add this line
            data_with_drive_ids.append(row_dict)
        
        return {"headers": headers, "data": data_with_drive_ids}

    except Exception as e:
        print(f"ERROR: Fallo al procesar los datos: {e}")
        # Proporcionar un error más detallado puede ayudar en el desarrollo
        raise HTTPException(
            status_code=500,
            detail=f"Error al procesar datos de Google Sheets o Drive: {str(e)}. "
                   "Verifica que las credenciales son válidas, los IDs de hoja/carpeta son correctos "
                   "y la cuenta de servicio tiene acceso."
        )

@app.get("/sheets/licencia-data")
async def get_licencia_sheet_data(request: Request):
    """
    Lee datos de la hoja de cálculo 'licencia' de Google y añade IDs de archivos de Google Drive para PDFs
    de forma eficiente.
    """
    spreadsheet_id = "1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA"
    range_name = "licencia!A1:V"
    form_key = "licencia"
    
    DRIVE_FOLDER_ID = "13QIHa4FES-bXp0rZsc6FNpi3xgfDB7hH" # Nuevo ID de carpeta para licencias

    try:
        # 1. Obtener todos los archivos de la carpeta de Google Drive de una sola vez
        query = f"'{DRIVE_FOLDER_ID}' in parents and mimeType = 'application/pdf' and trashed = false"
        drive_response = drive_service.files().list(
            q=query,
            spaces='drive',
            fields='files(id, name)'
        ).execute()
        
        drive_files = drive_response.get('files', [])
        
        # 2. Crear un mapa en memoria (diccionario) para búsqueda rápida: { 'nombre_del_archivo.pdf': 'id_del_archivo' }
        # Se normaliza el nombre a minúsculas para evitar problemas de mayúsculas/minúsculas.
        pdf_name_to_id_map = {file['name'].lower(): file['id'] for file in drive_files}

        # 3. Obtener los datos de la hoja de cálculo
        sheet_result = sheet_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range=range_name).execute()
        
        sheet_values = sheet_result.get('values', [])

        if not sheet_values:
            return {"headers": [], "data": [], "message": "No se encontraron datos en la hoja de cálculo."}
        
        headers = sheet_values[0]
        # Encontrar el índice de la columna 'id' (insensible a mayúsculas)
        try:
            id_column_index = [h.lower() for h in headers].index('id')
        except ValueError:
            # Si no hay columna 'id', no podemos asociar PDFs. Devolver los datos tal cual.
            data_rows = [dict(zip(headers, row)) for row in sheet_values[1:]]
            return {"headers": headers, "data": data_rows}

        # 4. Procesar las filas de la hoja y enriquecer con el ID del PDF desde el mapa
        data_with_drive_ids = []
        for i, row_values in enumerate(sheet_values[1:]): # Start enumerate from 0 for sheet_values[1:]
            sheet_row_number = i + 2 # +1 for header row, +1 for 0-based enumerate
            row_dict = {}
            # Rellenar con None si la fila es más corta que los encabezados
            for j, header in enumerate(headers):
                row_dict[header] = row_values[j] if j < len(row_values) else None

            # Obtener el nombre del PDF de la columna 'id'
            pdf_name_from_sheet = row_values[id_column_index] if id_column_index < len(row_values) else None
            
            # Usar la función auxiliar para buscar el PDF
            pdf_drive_id = resolve_pdf_ref(form_key, pdf_name_from_sheet, pdf_name_to_id_map)
            
            row_dict['pdf_drive_id'] = pdf_drive_id
            row_dict['sheet_row_number'] = sheet_row_number # Add this line
            data_with_drive_ids.append(row_dict)
        
        return {"headers": headers, "data": data_with_drive_ids}

    except Exception as e:
        print(f"ERROR: Fallo al procesar los datos: {e}")
        # Proporcionar un error más detallado puede ayudar en el desarrollo
        raise HTTPException(
            status_code=500,
            detail=f"Error al procesar datos de Google Sheets o Drive: {str(e)}. "
                   "Verifica que las credenciales son válidas, los IDs de hoja/carpeta son correctos "
                   "y la cuenta de servicio tiene acceso."
        )

@app.get("/sheets/formulario-81-d-data")
async def get_formulario_81_d_sheet_data(request: Request):
    """
    Lee datos de la hoja de cálculo '81_inciso_D' de Google y añade IDs de archivos de Google Drive para PDFs
    de forma eficiente.
    """
    spreadsheet_id = "1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA"
    range_name = "81_inciso_D!A1:J"
    form_key = "81_inciso_d"
    
    DRIVE_FOLDER_ID = "1QAwBtekeHsHU-6bUjn7ug2QgSElHtC8o" # ID de carpeta para Formulario 81_inciso_D

    try:
        # 1. Obtener todos los archivos de la carpeta de Google Drive de una sola vez
        query = f"'{DRIVE_FOLDER_ID}' in parents and mimeType = 'application/pdf' and trashed = false"
        drive_response = drive_service.files().list(
            q=query,
            spaces='drive',
            fields='files(id, name)'
        ).execute()
        
        drive_files = drive_response.get('files', [])
        
        # 2. Crear un mapa en memoria (diccionario) para búsqueda rápida: { 'nombre_del_archivo.pdf': 'id_del_archivo' }
        # Se normaliza el nombre a minúsculas para evitar problemas de mayúsculas/minúsculas.
        pdf_name_to_id_map = {file['name'].lower(): file['id'] for file in drive_files}

        # 3. Obtener los datos de la hoja de cálculo
        sheet_result = sheet_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range=range_name).execute()
        
        sheet_values = sheet_result.get('values', [])

        if not sheet_values:
            return {"headers": [], "data": [], "message": "No se encontraron datos en la hoja de cálculo."}
        
        headers = sheet_values[0]
        # Encontrar el índice de la columna 'id' (insensible a mayúsculas)
        try:
            id_column_index = [h.lower() for h in headers].index('id')
        except ValueError:
            # Si no hay columna 'id', no podemos asociar PDFs. Devolver los datos tal cual.
            data_rows = [dict(zip(headers, row)) for row in sheet_values[1:]]
            return {"headers": headers, "data": data_rows}

        # 4. Procesar las filas de la hoja y enriquecer con el ID del PDF desde el mapa
        data_with_drive_ids = []
        for i, row_values in enumerate(sheet_values[1:]): # Start enumerate from 0 for sheet_values[1:]
            sheet_row_number = i + 2 # +1 for header row, +1 for 0-based enumerate
            row_dict = {}
            # Rellenar con None si la fila es más corta que los encabezados
            for j, header in enumerate(headers):
                row_dict[header] = row_values[j] if j < len(row_values) else None

            # Obtener el nombre del PDF de la columna 'id'
            pdf_name_from_sheet = row_values[id_column_index] if id_column_index < len(row_values) else None
            
            # Usar la función auxiliar para buscar el PDF
            pdf_drive_id = resolve_pdf_ref(form_key, pdf_name_from_sheet, pdf_name_to_id_map)
            
            row_dict['pdf_drive_id'] = pdf_drive_id
            row_dict['sheet_row_number'] = sheet_row_number # Add this line
            data_with_drive_ids.append(row_dict)
        
        return {"headers": headers, "data": data_with_drive_ids}

    except Exception as e:
        print(f"ERROR: Fallo al procesar los datos: {e}")
        # Proporcionar un error más detallado puede ayudar en el desarrollo
        raise HTTPException(
            status_code=500,
            detail=f"Error al procesar datos de Google Sheets o Drive: {str(e)}. "
                   "Verifica que las credenciales son válidas, los IDs de hoja/carpeta son correctos "
                   "y la cuenta de servicio tiene acceso."
        )

@app.get("/sheets/formulario-81-f-data")
async def get_formulario_81_f_sheet_data(request: Request):
    """
    Lee datos de la hoja de cálculo '81_inciso_F' de Google y añade IDs de archivos de Google Drive para PDFs
    de forma eficiente.
    """
    spreadsheet_id = "1VohQVfx1rmnV8nkT3cxQdx996bj0BkeLovAmqYZXuMA"
    range_name = "81_inciso_F!A1:J"
    form_key = "81_inciso_f"
    
    DRIVE_FOLDER_ID = "1mi00TEyRbjaOosGwyFjsSo-OrFRGcF9d" # ID de carpeta para Formulario 81_inciso_F

    try:
        # 1. Obtener todos los archivos de la carpeta de Google Drive de una sola vez
        query = f"'{DRIVE_FOLDER_ID}' in parents and mimeType = 'application/pdf' and trashed = false"
        drive_response = drive_service.files().list(
            q=query,
            spaces='drive',
            fields='files(id, name)'
        ).execute()
        
        drive_files = drive_response.get('files', [])
        
        # 2. Crear un mapa en memoria (diccionario) para búsqueda rápida: { 'nombre_del_archivo.pdf': 'id_del_archivo' }
        # Se normaliza el nombre a minúsculas para evitar problemas de mayúsculas/minúsculas.
        pdf_name_to_id_map = {file['name'].lower(): file['id'] for file in drive_files}

        # 3. Obtener los datos de la hoja de cálculo
        sheet_result = sheet_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range=range_name).execute()
        
        sheet_values = sheet_result.get('values', [])

        if not sheet_values:
            return {"headers": [], "data": [], "message": "No se encontraron datos en la hoja de cálculo."}
        
        headers = sheet_values[0]
        # Encontrar el índice de la columna 'id' (insensible a mayúsculas)
        try:
            id_column_index = [h.lower() for h in headers].index('id')
        except ValueError:
            # Si no hay columna 'id', no podemos asociar PDFs. Devolver los datos tal cual.
            data_rows = [dict(zip(headers, row)) for row in sheet_values[1:]]
            return {"headers": headers, "data": data_rows}

        # 4. Procesar las filas de la hoja y enriquecer con el ID del PDF desde el mapa
        data_with_drive_ids = []
        for i, row_values in enumerate(sheet_values[1:]): # Start enumerate from 0 for sheet_values[1:]
            sheet_row_number = i + 2 # +1 for header row, +1 for 0-based enumerate
            row_dict = {}
            # Rellenar con None si la fila es más corta que los encabezados
            for j, header in enumerate(headers):
                row_dict[header] = row_values[j] if j < len(row_values) else None

            # Obtener el nombre del PDF de la columna 'id'
            pdf_name_from_sheet = row_values[id_column_index] if id_column_index < len(row_values) else None
            
            # Usar la función auxiliar para buscar el PDF
            pdf_drive_id = resolve_pdf_ref(form_key, pdf_name_from_sheet, pdf_name_to_id_map)
            
            row_dict['pdf_drive_id'] = pdf_drive_id
            row_dict['sheet_row_number'] = sheet_row_number # Add this line
            data_with_drive_ids.append(row_dict)
        
        return {"headers": headers, "data": data_with_drive_ids}

    except Exception as e:
        print(f"ERROR: Fallo al procesar los datos: {e}")

# ... (Previous code)

        # Proporcionar un error más detallado puede ayudar en el desarrollo
        raise HTTPException(
            status_code=500,
            detail=f"Error al procesar datos de Google Sheets o Drive: {str(e)}. "
                   "Verifica que las credenciales son válidas, los IDs de hoja/carpeta son correctos "
                   "y la cuenta de servicio tiene acceso."
        )





