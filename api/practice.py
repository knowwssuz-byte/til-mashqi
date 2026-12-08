"""Create and publish a marked CEFR practice PDF with a QR link."""
import json
import os
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cert_config import SITE, new_key, pdf_url
from cloud_store import PrivateStore, StorageError
from report import render
from samples import SampleCatalog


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


def normalize(payload):
    if not isinstance(payload, dict):
        raise ValueError('Forma ma’lumotlarini tekshiring.')
    scores = payload.get('scores')
    if not isinstance(scores, list) or len(scores) != 4 or any(type(x) is not int or not 0 <= x <= 75 for x in scores):
        raise ValueError('To‘rtta butun ballni 0 dan 75 gacha kiriting.')
    return {
        'first_name': normalize_name(payload.get('firstName')),
        'last_name': normalize_name(payload.get('lastName')),
        'patronymic': normalize_name(payload.get('patronymic', ''), optional=True),
        'scores': scores,
    }


def build_report(form, store, origin):
    key = new_key()
    url = pdf_url(origin, key)
    date = datetime.now(timezone(timedelta(hours=5))).date().isoformat()
    values = {**form, 'passport': '—', 'student_id': 'TM-' + key[:8].upper(), 'issued': date}
    catalog = SampleCatalog(store, origin)
    active, _ = catalog.current()
    template = catalog.asset(active['template'], 'base.pdf')
    document = render(values, None, url, base=template, practice=True)
    published = store.publish_pdf(key, document)
    if published != document:
        raise StorageError('Practice document key conflict.')
    return document, url


class handler(BaseHTTPRequestHandler):
    def send_data(self, status, content_type, body, url=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        if url is not None:
            self.send_header('Content-Disposition', 'attachment; filename="CEFR-namuna.pdf"')
            self.send_header('X-Practice-Url', url)
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, message):
        return self.send_data(status, 'application/json', json.dumps({'error': message}).encode())

    def do_POST(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 4096 or self.headers.get_content_type() != 'application/json':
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
        return self.send_data(200, 'application/pdf', document, url)
