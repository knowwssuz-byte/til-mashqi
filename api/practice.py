"""Create and publish a marked CEFR practice PDF with a QR link."""
import base64
import binascii
import io
import json
import re
import secrets
import os
import sys
import unicodedata
from datetime import date
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cert_config import SITE, new_key, pdf_url
from cloud_store import PrivateStore, StorageError
from report import page_image, prepare_photo, render
from samples import SampleCatalog

MAX_REQUEST_BYTES = 1_000_000
MAX_PORTRAIT_BYTES = 700_000
MAX_PREVIEW_RESPONSE_BYTES = 4_200_000


def normalize_name(value, optional=False):
    if not isinstance(value, str):
        raise ValueError('Ism va familiyani kiriting.')
    name = ' '.join(unicodedata.normalize('NFC', value).split())
    if optional and not name:
        return ''
    if not 1 <= len(name) <= 55 or not any(c.isalpha() for c in name) or any(
        not (c.isalpha() or unicodedata.category(c).startswith('M') or c in " .-’‘ʻʼ'") for c in name
    ):
        raise ValueError('Ism maydonlariga 55 tagacha harf kiriting.')
    return name.upper()


def passport_fields(payload):
    raw = payload.get('passport')
    if raw not in (None, ''):
        if not isinstance(raw, str) or not re.fullmatch(r'[A-Za-z]{2} ?[0-9]{7}', raw):
            raise ValueError('Pasport raqamini AD 3443344 shaklida kiriting.')
        compact = raw.replace(' ', '').upper()
        return compact[:2] + ' ' + compact[2:], compact[:2] + ' •••••' + compact[-2:]

    # A cached version of the form may send only the masked value.
    masked = payload.get('passportMasked')
    if masked is not None and (not isinstance(masked, str) or not re.fullmatch(r'[A-Z]{2} •{5}[0-9]{2}', masked)):
        raise ValueError('Pasport maydonini tekshiring.')
    return (masked or '—',) * 2


def normalize(payload):
    if not isinstance(payload, dict):
        raise ValueError('Forma ma’lumotlarini tekshiring.')
    scores = payload.get('scores')
    if not isinstance(scores, list) or len(scores) != 4 or any(type(x) is not int or not 0 <= x <= 75 for x in scores):
        raise ValueError('To‘rtta butun ballni 0 dan 75 gacha kiriting.')
    issued = payload.get('issued')
    if not isinstance(issued, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', issued):
        raise ValueError('Boshlanish sanasini kiriting.')
    try:
        start = date.fromisoformat(issued)
    except ValueError:
        raise ValueError('Boshlanish sanasi noto‘g‘ri.') from None
    if not 1900 <= start.year <= 2097:
        raise ValueError('Boshlanish yili 1900–2097 oralig‘ida bo‘lsin.')
    passport, shared_passport = passport_fields(payload)
    encoded = payload.get('portrait')
    photo = None
    if encoded is not None:
        if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_PORTRAIT_BYTES + 2) // 3):
            raise ValueError('Surat hajmi juda katta.')
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError('Surat ochilmadi. Boshqa fayl tanlang.') from None
        if len(raw) > MAX_PORTRAIT_BYTES:
            raise ValueError('Surat hajmi juda katta.')
        photo = prepare_photo(raw)
    return {
        'issued': start.isoformat(),
        'passport': passport,
        'shared_passport': shared_passport,
        'photo': photo,
        'first_name': normalize_name(payload.get('firstName')),
        'last_name': normalize_name(payload.get('lastName')),
        'patronymic': normalize_name(payload.get('patronymic', ''), optional=True),
        'scores': scores,
    }


def build_report(form, store, origin):
    key = new_key()
    url = pdf_url(origin, key)
    issued = date.fromisoformat(form['issued'])
    student_id = f'{issued.year % 100:02d}BBA{secrets.randbelow(10_000_000):07d}XN'
    values = {**form, 'student_id': student_id}
    catalog = SampleCatalog(store, origin)
    active, _ = catalog.current()
    template = catalog.asset(active['template'], 'base.pdf')
    shared_values = {**values, 'passport': form['shared_passport']}
    shared_document = render(shared_values, form['photo'], url, base=template, practice=True)
    if form['passport'] == form['shared_passport']:
        document = shared_document
    else:
        document = render(values, form['photo'], url, base=template, practice=True)
    published = store.publish_pdf(key, shared_document)
    if published != shared_document:
        raise StorageError('Practice document key conflict.')
    return document, url


def preview_response(document):
    """Send the exact downloadable PDF and a mobile-friendly preview together."""
    if len(document) >= MAX_PREVIEW_RESPONSE_BYTES:
        return 'application/pdf', document
    preview = io.BytesIO()
    page_image(document, 1.55).save(preview, 'WEBP', quality=87, method=4)
    picture = preview.getvalue()
    if len(document) + len(picture) + 1024 > MAX_PREVIEW_RESPONSE_BYTES:
        return 'application/pdf', document

    boundary = secrets.token_hex(24)
    parts = []
    for name, mime, content in (
        ('pdf', 'application/pdf', document),
        ('preview', 'image/webp', picture),
    ):
        header = (
            f'--{boundary}\r\n'
            f'Content-Disposition: form-data; name="{name}"; filename="{name}"\r\n'
            f'Content-Type: {mime}\r\n\r\n'
        )
        parts.extend((header.encode('ascii'), content, b'\r\n'))
    parts.append(f'--{boundary}--\r\n'.encode('ascii'))
    return f'multipart/form-data; boundary={boundary}', b''.join(parts)


class handler(BaseHTTPRequestHandler):
    def send_data(self, status, content_type, body, url=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('Content-Length', str(len(body)))
        if content_type == 'application/pdf':
            self.send_header('Content-Disposition', 'attachment; filename="CEFR-namuna.pdf"')
        if url is not None:
            self.send_header('X-Practice-Url', url)
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, message):
        return self.send_data(status, 'application/json', json.dumps({'error': message}).encode())

    def do_POST(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_REQUEST_BYTES or self.headers.get_content_type() != 'application/json':
                return self.error(400, 'Forma ma’lumotlarini tekshiring.')
            form = normalize(json.loads(self.rfile.read(size)))
        except (json.JSONDecodeError, UnicodeError):
            return self.error(400, 'Forma ma’lumotlarini tekshiring.')
        except ValueError as err:
            return self.error(400, str(err))

        host = os.environ.get('VERCEL_URL') if os.environ.get('VERCEL_ENV') == 'preview' else None
        origin = 'https://' + host if host else SITE
        try:
            document, url = build_report(form, PrivateStore(), origin)
        except (StorageError, FileNotFoundError, OSError, ValueError) as err:
            print('Practice PDF:', type(err).__name__, flush=True)
            return self.error(503, 'PDF saqlanmadi. Birozdan keyin qayta urinib ko‘ring.')
        content_type, body = 'application/pdf', document
        if 'multipart/form-data' in self.headers.get('Accept', ''):
            try:
                content_type, body = preview_response(document)
            except (OSError, RuntimeError, ValueError) as err:
                print('Practice preview:', type(err).__name__, flush=True)
        return self.send_data(200, content_type, body, url)
