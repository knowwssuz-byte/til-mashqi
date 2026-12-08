"""Public document addresses, sample identity and Telegram command labels."""
import os
import re
import secrets
from urllib.parse import urlsplit

SITE = "https://til-mashqi-bot.vercel.app"
DEMO_KEY = "QR8CVJ4D5TIEHbX_igpSZY3vxz_4zhBL"
DEMO_STUDENT_ID = "23BBA1046827XN"
KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{32}\Z")
LEGACY_PDF_PREFIX = "certificates/v1/"
PDF_PREFIX = "certificates/v2/"
EXPORT_PREFIX = "certificates/exports/"
FILENAME_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,80}\.pdf\Z")
COMMANDS = [
    ("start", "🏠 Bosh menyu"),
    ("yangi", "Sertifikat tayyorlash"), ("namuna", "Namunaviy PDF"),
    ("ortga", "Oldingi qadam"), ("bekor", "Qoralamani yopish"),
    ("balans", "Balans va cheklar"),
    ("tolov", "Telegram Stars bilan hisobni to‘ldirish"), ("taklif", "Shaxsiy taklif havolasi"),
    ("pdfs", "Sotib olingan PDFlar"), ("oxirgi", "Oxirgi PDFni qayta olish"),
    ("terms", "To‘lov shartlari"), ("paysupport", "To‘lov bo‘yicha adminga murojaat"),
    ("id", "Telegram ID raqamim"), ("yordam", "Buyruqlar va foydalanish"),
]


def new_key():
    return secrets.token_urlsafe(24)


def document_filename(data):
    passport = data.get("passport", "")
    identifier = passport if re.fullmatch(r"[A-Z]{2}[0-9]{7}", passport) else data["student_id"]
    filename = f"{identifier}.pdf"
    return filename if FILENAME_PATTERN.fullmatch(filename) else "Sertifikat.pdf"


def pdf_url(origin, key):
    if not KEY_PATTERN.fullmatch(key):
        raise ValueError("Invalid document key.")
    return origin.rstrip("/") + "/c/" + key


def local_origin(port):
    base = os.environ.get("CERT_PUBLIC_URL", f"http://127.0.0.1:{port}").strip().rstrip("/")
    url = urlsplit(base)
    if (url.scheme not in {"http", "https"} or not url.hostname or url.username or
            url.password or url.query or url.fragment or url.path):
        raise ValueError("CERT_PUBLIC_URL uchun saytning to‘liq manzilini kiriting.")
    return base
