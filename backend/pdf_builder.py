"""PDFs de autorización RRHH Traful (estilo APROBADO, con logos oficiales)."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
LOGO_FULL = ASSETS_DIR / "logo-traful.png"
LOGO_ESCUDO = ASSETS_DIR / "escudo-traful.png"
ORG_NAME = "Comisión de Fomento Villa Traful"


def _draw_aprobado_stamp(c: canvas.Canvas, width: float) -> None:
    """Sello rojo APROBADO abajo a la derecha, como los PDF viejos."""
    x = width - 6.2 * cm
    y = 2.8 * cm
    c.saveState()
    c.setStrokeColorRGB(0.75, 0.05, 0.05)
    c.setFillColorRGB(0.85, 0.05, 0.05)
    c.setLineWidth(3)
    c.roundRect(x, y, 4.6 * cm, 1.6 * cm, 6, stroke=1, fill=0)
    c.setFont("Helvetica-Bold", 18)
    c.drawCentredString(x + 2.3 * cm, y + 0.55 * cm, "APROBADO")
    c.restoreState()


def _load_logo_reader(path: Path) -> ImageReader | None:
    if not path.exists():
        return None
    # Reportlab + mask="auto" puede borrar logos con fondo blanco.
    # Convertimos a RGB plano para dibujarlos siempre visibles.
    try:
        from PIL import Image

        im = Image.open(path).convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        rgb = Image.alpha_composite(bg, im).convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, format="PNG")
        buf.seek(0)
        return ImageReader(buf)
    except Exception:
        return ImageReader(str(path))


def _draw_header(c: canvas.Canvas, width: float, height: float, title: str) -> float:
    logo = _load_logo_reader(LOGO_FULL) or _load_logo_reader(LOGO_ESCUDO)
    if logo is not None:
        iw, ih = logo.getSize()
        max_w = 12 * cm
        max_h = 3.0 * cm
        scale = min(max_w / iw, max_h / ih)
        draw_w = iw * scale
        draw_h = ih * scale
        x = (width - draw_w) / 2
        y = height - 0.7 * cm - draw_h
        c.drawImage(logo, x, y, width=draw_w, height=draw_h, preserveAspectRatio=True, anchor="c")
        title_y = y - 1.0 * cm
    else:
        c.setFont("Helvetica-Bold", 13)
        c.drawCentredString(width / 2, height - 1.5 * cm, ORG_NAME)
        title_y = height - 2.6 * cm

    c.setFillColorRGB(0.1, 0.1, 0.1)
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(width / 2, title_y, title)
    title_width = c.stringWidth(title, "Helvetica-Bold", 16)
    c.setStrokeColorRGB(0.1, 0.1, 0.1)
    c.setLineWidth(1)
    c.line(
        (width - title_width) / 2,
        title_y - 0.15 * cm,
        (width + title_width) / 2,
        title_y - 0.15 * cm,
    )
    return title_y - 1.0 * cm


def _draw_fields(c: canvas.Canvas, y: float, fields: list[tuple[str, str]]) -> float:
    left = 2 * cm
    for label, value in fields:
        if y < 5 * cm:
            c.showPage()
            y = A4[1] - 2 * cm
        text = f"{label}: {value or '-'}"
        c.setFont("Helvetica", 11)
        max_chars = 85
        lines = [text[i : i + max_chars] for i in range(0, max(len(text), 1), max_chars)]
        for line in lines:
            c.drawString(left, y, line)
            y -= 0.55 * cm
        y -= 0.15 * cm
    return y


def _draw_attachment_image(c: canvas.Canvas, y: float, width: float, image_bytes: bytes) -> float:
    try:
        img = ImageReader(io.BytesIO(image_bytes))
        iw, ih = img.getSize()
        max_w = width - 4 * cm
        max_h = 8 * cm
        scale = min(max_w / iw, max_h / ih, 1.0)
        draw_w = iw * scale
        draw_h = ih * scale
        if y - draw_h < 5 * cm:
            c.showPage()
            y = A4[1] - 2 * cm
        c.setFont("Helvetica-Bold", 11)
        c.drawString(2 * cm, y, "Adjunto certificado:")
        y -= 0.4 * cm
        c.drawImage(img, 2 * cm, y - draw_h, width=draw_w, height=draw_h, preserveAspectRatio=True, mask="auto")
        return y - draw_h - 0.4 * cm
    except Exception:
        return y


def build_authorization_pdf(
    title: str,
    fields: list[tuple[str, str]],
    footer_note: str | None = None,
    attachment_image: bytes | None = None,
    attachment_url: str | None = None,
    show_aprobado: bool = True,
) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    y = _draw_header(c, width, height, title)
    y = _draw_fields(c, y, fields)

    if attachment_image:
        # La imagen va embebida en el PDF (no usar URL larga: al cortarse el link da 404).
        y = _draw_attachment_image(c, y, width, attachment_image)
    elif attachment_url:
        c.setFont("Helvetica-Bold", 11)
        c.drawString(2 * cm, y, "Adjunto certificado:")
        y -= 0.55 * cm
        c.setFont("Helvetica", 9)
        c.setFillColorRGB(0.1, 0.3, 0.7)
        # Link PDF real con la URL completa (sin partir el texto clickeable).
        link_label = "Abrir imagen adjunta"
        c.drawString(2 * cm, y, link_label)
        label_w = c.stringWidth(link_label, "Helvetica", 9)
        c.linkURL(
            attachment_url,
            (2 * cm, y - 0.1 * cm, 2 * cm + label_w, y + 0.35 * cm),
            relative=0,
        )
        c.setFillColorRGB(0, 0, 0)
        y -= 0.6 * cm

    if show_aprobado:
        # Escudo chico cerca del sello APROBADO (solo autorización desde el tablero)
        escudo = _load_logo_reader(LOGO_ESCUDO)
        if escudo is not None:
            try:
                c.drawImage(
                    escudo,
                    width - 4.4 * cm,
                    4.7 * cm,
                    width=2.6 * cm,
                    height=2.6 * cm,
                    preserveAspectRatio=True,
                )
            except Exception:
                pass
        _draw_aprobado_stamp(c, width)

    c.setFont("Helvetica", 8)
    c.setFillColorRGB(0.4, 0.4, 0.4)
    stamp = datetime.now().strftime("%d/%m/%Y %H:%M")
    if footer_note:
        note = footer_note
    elif show_aprobado:
        note = "Documento generado por Recursos Humanos Traful."
    else:
        note = "Comprobante de carga. Este documento NO es una autorización."
    c.drawString(1.5 * cm, 1.2 * cm, note)
    c.drawRightString(width - 1.5 * cm, 1.2 * cm, stamp)

    c.showPage()
    c.save()
    return buffer.getvalue()
