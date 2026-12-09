"""Fill the user's original PDF page after its personal data has been removed."""
from __future__ import annotations

import io
import struct
import threading
import warnings
from datetime import date
from functools import lru_cache
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from reportlab.graphics.barcode import qrencoder
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


from cert_config import DEMO_STUDENT_ID, document_filename

ASSETS = Path(__file__).resolve().parent / "assets"
TEMPLATE = ASSETS / "sertifikat_namuna_asosi.pdf"
FIELD_FONT_PATH = ASSETS / "fonts" / "DejaVuSerifCondensed-Bold.ttf"
FIELD_FONT = "DejaVuSerifCondensedBold"
SKILLS = (("Tinglab tushunish", "Listening"), ("O‘qish", "Reading"),
          ("Yozish", "Writing"), ("Gapirish", "Speaking"))
MAX_SCORE = 75
MAX_PHOTO_BYTES = 10 * 1024 * 1024
PORTRAIT_SIZE = (450, 579)
# Coordinates are PDF points measured on the uploaded page, from the top left.
PHOTO = (471.0, 360.277, 546.0, 456.742)
QR = (207.0, 656.0, 343.0, 792.0)
PRACTICE_QR = (225.0, 674.0, 325.0, 774.0)
SCORE_ORIGINS = ((225.0, 550.04), (345.0, 550.16),
                 (226.5, 601.96), (345.0, 603.52))
_pdf_lock = threading.RLock()
_pdfium_lock = threading.Lock()


def mean_score(scores):
    return (sum(scores) * 2 + len(scores)) // (2 * len(scores))


def display_date(iso):
    day = date.fromisoformat(iso)
    return f"{day.day:02d}.{day.month:02d}.{day.year:04d}"


def expiration_date(issued):
    start = date.fromisoformat(issued)
    day = 28 if (start.month, start.day) == (2, 29) else start.day
    return start.replace(year=start.year + 2, day=day).isoformat()


class PhotoError(ValueError):
    pass


def prepare_photo(data: bytes) -> bytes:
    """Check the actual image, apply phone rotation, and retain a small portrait."""
    if len(data) > MAX_PHOTO_BYTES:
        raise PhotoError("Surat 10 MB gacha bo‘lishi kerak.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as original:
                if original.format not in {"JPEG", "PNG", "WEBP"}:
                    raise PhotoError("JPG, PNG yoki WEBP surat yuboring.")
                if original.width * original.height > 36_000_000:
                    raise PhotoError("Surat juda katta. Uni Telegramda «Rasm» sifatida yuboring.")
                original.draft("RGB", (1200, 1600))
                fitted = ImageOps.fit(
                    ImageOps.exif_transpose(original).convert("RGBA"),
                    PORTRAIT_SIZE, Image.Resampling.LANCZOS, centering=(0.5, 0.40)
                )
                result = Image.new("RGB", fitted.size, "white")
                result.paste(fitted, mask=fitted.getchannel("A"))
                out = io.BytesIO()
                result.save(out, "JPEG", quality=94)
                return out.getvalue()
    except PhotoError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise PhotoError("Surat juda katta. Kichikroq nusxasini yuboring.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError, struct.error) as exc:
        raise PhotoError("Rasm ochilmadi. JPG, PNG yoki WEBP suratni qayta yuboring.") from exc


@lru_cache(maxsize=1)
def template_info():
    with _pdf_lock:
        base = TEMPLATE.read_bytes()
        reader = PdfReader(io.BytesIO(base))
        if len(reader.pages) != 1:
            raise ValueError("Expected a single source certificate page.")
        page = reader.pages[0]
        if page.get("/Annots") or page.extract_text().strip():
            raise ValueError("The working page must contain only the marked artwork.")
        pdfmetrics.registerFont(TTFont(FIELD_FONT, str(FIELD_FONT_PATH)))
        return base, float(page.mediabox.width), float(page.mediabox.height)


def practice_level(score):
    # UZBMB's published 0–75 multilevel scale, applied to the entered practice scores.
    if score >= 65:
        return "C1"
    if score >= 51:
        return "B2"
    if score >= 38:
        return "B1"
    return "B1dan quyi"


def field_text(c, height, x, baseline, text, size=9):
    c.setFont(FIELD_FONT, size)
    c.drawString(x, height-baseline, str(text))


def name_in_field(c, height, baseline, value):
    # The measured original baseline and type size apply to ordinary names.
    value = value.upper()
    left, available = 225.0, 232.0
    width = pdfmetrics.stringWidth(value, FIELD_FONT, 9)
    if width <= available * 1.4:
        field_text(c, height, left, baseline, value, min(9, 9*available/max(1, width)))
        return
    half = len(value)//2
    breaks = [i for i, ch in enumerate(value) if ch in " -‐‑" and 0 < i < len(value)-1]
    split = min(breaks, key=lambda i: abs(i-half)) + 1 if breaks else half
    lines = [value[:split].strip(), value[split:].strip()]
    max_at_one = max(pdfmetrics.stringWidth(s, FIELD_FONT, 1) for s in lines)
    size = min(7.15, available/max(1, max_at_one))
    if size < 6 and breaks:
        lines = [value[:half], value[half:]]
        max_at_one = max(pdfmetrics.stringWidth(s, FIELD_FONT, 1) for s in lines)
        size = min(7.15, available/max(1, max_at_one))
    for i, line in enumerate(lines):
        field_text(c, height, left, baseline-3.6+i*(size+.55), line, size)


def add_portrait(c, height, photo, data):
    x1, y1, x2, y2 = PHOTO
    w, h = x2-x1, y2-y1
    if photo:
        with Image.open(io.BytesIO(photo)) as src:
            if src.format == "JPEG" and src.mode == "RGB" and src.size == PORTRAIT_SIZE:
                # Keep the prepared crop and embed its JPEG stream directly.
                portrait = ImageReader(io.BytesIO(photo))
            else:
                fitted = ImageOps.fit(src.convert("RGB"), PORTRAIT_SIZE,
                                      Image.Resampling.LANCZOS, centering=(.5,.40))
                portrait = ImageReader(fitted)
            c.drawImage(portrait, x1, height-y2, w, h)
    else:
        c.saveState()
        c.setFillColorRGB(.94,.93,.9)
        c.rect(x1,height-y2,w,h,fill=1,stroke=0)
        c.setFillColorRGB(.35,.32,.28)
        c.setFont(FIELD_FONT, 23)
        initials = (data["first_name"][:1]+data["last_name"][:1]).upper()
        c.drawCentredString((x1+x2)/2,height-(y1+y2)/2-8,initials)
        c.restoreState()


def add_qr(c, height, url, bounds):
    x1,y1,x2,y2 = bounds
    code = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.L)
    code.addData(url)
    code.make()
    quiet = 4
    n = code.getModuleCount()
    # One lossless, non-interpolated module grid avoids hairlines between rows
    # when a PDF viewer rasterizes the whole page for a phone.
    side = n + 2*quiet
    grid = Image.new("L", (side, side), 255)
    for row, cells in enumerate(code.modules):
        for col, dark in enumerate(cells):
            if dark:
                grid.putpixel((quiet+col, quiet+row), 0)
    pixels = grid.resize((side * 6, side * 6), Image.Resampling.NEAREST)
    c.drawImage(ImageReader(pixels), x1, height-y2, x2-x1, y2-y1)


def fill_page(data, photo, url, width, height, *, practice=False):
    output = io.BytesIO()
    c = canvas.Canvas(output, pagesize=(width,height), pageCompression=1, invariant=1)
    overall = mean_score(data["scores"])
    field_text(c,height,352.5,340.69,data["student_id"])
    field_text(c,height,330,397.75,data["passport"])
    name_in_field(c,height,415.80,data["last_name"])
    name_in_field(c,height,433.86,data["first_name"])
    name_in_field(c,height,452.66,data.get("patronymic") or "—")
    field_text(c,height,180,502.68,"INGLIZ TILI")
    level = practice_level(overall)
    level_x = 502.5 if len(level) == 2 else 508.5-pdfmetrics.stringWidth(level,FIELD_FONT,9)/2
    field_text(c,height,level_x,503.49,level)
    for (x,y), score in zip(SCORE_ORIGINS,data["scores"]):
        field_text(c,height,x,y,score)
    field_text(c,height,498.75,550.85,overall)
    field_text(c,height,150,665.13,display_date(data["issued"]))
    field_text(c,height,450,664.32,display_date(expiration_date(data["issued"])))
    field_text(c,height,393.75,714.68,"M.KARIMOV")
    if practice:
        field_text(c,height,46,height-21," ",10)
    add_portrait(c,height,photo,data)
    add_qr(c,height,url,PRACTICE_QR if practice else QR)
    c.showPage()
    c.save()
    return output.getvalue()


def render(data, photo, url, *, base=None, practice=False):
    # The original page remains the base page of the output PDF. Only the variable
    # fields are merged. The large mark belongs to the existing background image.
    with _pdf_lock:
        bundled, width, height = template_info()
        writer = PdfWriter()
        source = PdfReader(io.BytesIO(base if base is not None else bundled)).pages[0]
        page = writer.add_page(source)
        fields = PdfReader(io.BytesIO(fill_page(data, photo, url, width, height, practice=practice))).pages[0]
        page.merge_page(fields)
        x1,y1,x2,y2 = PRACTICE_QR if practice else QR
        writer.add_annotation(0, Link(rect=(x1,height-y2,x2,height-y1),url=url))
        writer.add_metadata({"/Title": "NAMUNA · sertifikat", "/Author": "Til mashqi",
                             "/CertificateFilename": document_filename(data)})
        out=io.BytesIO()
        writer.write(out)
        return out.getvalue()


def page_image(pdf, scale, *, forms=False):
    # PDFium is process-global and not thread-safe. Copy the pixels before closing it.
    with _pdfium_lock:
        document=pdfium.PdfDocument(pdf)
        try:
            if forms:
                document.init_forms()
            page=document[0]
            try:
                bitmap=page.render(scale=scale)
                try:
                    return bitmap.to_pil().convert("RGB").copy()
                finally:
                    bitmap.close()
            finally:
                page.close()
        finally:
            document.close()


def certificate_image(data, photo, url, scale=1.67):
    return page_image(render(data,photo,url), scale)


def preview_jpeg(image):
    image.thumbnail((1600,2200),Image.Resampling.LANCZOS)
    out=io.BytesIO()
    image.save(out,"JPEG",quality=93,subsampling=0,optimize=True)
    return out.getvalue()


def demo_data():
    issued = "2026-12-02"
    return {"first_name":"ALIYA", "last_name":"NAMUNA", "passport":"AB0012345",
            "patronymic":"ABROR QIZI", "student_id":DEMO_STUDENT_ID, "scores":[62,59,54,61],
            "issued":issued, "expires":expiration_date(issued)}
