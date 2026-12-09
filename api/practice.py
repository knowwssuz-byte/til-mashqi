"""Create and publish a marked CEFR practice PDF with a QR link."""
import base64
import binascii
import hashlib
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
from accounts import AccountError, Accounts, same_origin
from cert_config import SITE, new_key, pdf_url
from cloud_store import Conflict, PrivateStore, StorageError
from report import page_image, prepare_photo, render
from ielts import render_practice
from samples import SampleCatalog
from wallet import Wallets, amount, now, validate_id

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
    exam = payload.get('exam', 'cefr')
    if exam not in ('cefr', 'ielts'):
        raise ValueError('Imtihon turini tekshiring.')
    if not isinstance(scores, list) or len(scores) != 4:
        raise ValueError('To‘rtta ballni kiriting.')
    if exam == 'ielts':
        if any(type(x) not in (int, float) or not 0 <= x <= 9 or x * 2 % 1 for x in scores):
            raise ValueError('IELTS ballari 0–9 oralig‘ida 0.5 qadam bilan kiritiladi.')
        scores = [float(x) for x in scores]
    elif any(type(x) is not int or not 0 <= x <= 75 for x in scores):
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
    details = {}
    if exam == 'ielts' and 'details' in payload:
        raw_details = payload['details']
        if not isinstance(raw_details, dict):
            raise ValueError('IELTS ma’lumotlarini tekshiring.')
        for key in ('centre', 'candidate', 'birth', 'sex', 'origin', 'nationality', 'language', 'issue'):
            value = raw_details.get(key, '')
            if not isinstance(value, str) or len(value) > 48 or not value.isprintable():
                raise ValueError('IELTS maydonlarini tekshiring.')
            if value and key in ('birth', 'issue'):
                value = date.fromisoformat(value).strftime('%d/%m/%Y')
            details[key] = value.strip().upper()
        if details['sex'] not in ('', 'M', 'F'):
            raise ValueError('Jinsni tanlang.')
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
        **({'details': details} if details else {}),
        **({'exam': exam} if exam == 'ielts' else {}),
    }


def prepare_order(form, catalog, price, fingerprint):
    issued = date.fromisoformat(form['issued'])
    student_id = f'{issued.year % 100:02d}BBA{secrets.randbelow(10_000_000):07d}XN'
    if form.get('exam') == 'ielts':
        return dict(key=new_key(), origin=catalog.origin, price=price,
                    fingerprint=fingerprint, at=now(), exam='ielts')
    active, _ = catalog.current()
    return {
        'key': new_key(), 'student_id': student_id, 'template': active['template'],
        'origin': catalog.origin, 'price': price, 'fingerprint': fingerprint, 'at': now(),
    }


def build_report(form, store, catalog, order, *, publish):
    url = pdf_url(order['origin'], order['key'])

    same_passport = form['passport'] == form['shared_passport'] and not form.get('details')
    if not publish and same_passport:
        existing = store.read_pdf(order['key'])
        if existing is None:
            raise StorageError('Published practice PDF could not be read.')
        return existing, url
    shared_values = {**form, 'passport': form['shared_passport']}
    if form.get('details'):
        shared_values['details'] = {**form['details'], 'birth': '—', 'candidate': '—'}
    if order.get('exam') == 'ielts':
        document = render_practice(form, url)
        if publish and not same_passport:
            shared = render_practice(shared_values, url)
    else:
        template = catalog.asset(order['template'], 'base.pdf')
        def make_pdf(values):
            data = {**values, 'student_id': order['student_id']}
            return render(data, form['photo'], url, base=template, practice=True)
        document = make_pdf(form)
        if publish and not same_passport:
            shared = make_pdf(shared_values)
    if publish:
        if same_passport:
            shared = document
        if store.publish_pdf(order['key'], shared) != shared:
            raise StorageError('Practice document key conflict.')
    return document, url


def document_image(document, mime='image/webp'):
    output = io.BytesIO()
    image = page_image(document, 1.55)
    if mime == 'image/png':
        image.save(output, 'PNG')
    else:
        image.save(output, 'WEBP', quality=87, method=4)
    return output.getvalue()


def preview_response(document):
    """Send the exact downloadable PDF and a mobile-friendly preview together."""
    if len(document) >= MAX_PREVIEW_RESPONSE_BYTES:
        return 'application/pdf', document
    picture = document_image(document)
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
    def get_archive(self):
        return PrivateStore()

    def send_data(self, status, content_type, body, url=None, balance=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('Content-Length', str(len(body)))
        if content_type == 'application/pdf':
            self.send_header('Content-Disposition', 'attachment; filename="Namuna.pdf"')
        if url is not None:
            self.send_header('X-Practice-Url', url)
        if balance is not None:
            self.send_header('X-Freeget-Balance', str(balance))
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, message, code=None):
        return self.send_data(status, 'application/json', json.dumps({'error': message, 'code': code}).encode())

    def read_form(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_REQUEST_BYTES or self.headers.get_content_type() != 'application/json':
                raise ValueError('Forma ma’lumotlarini tekshiring.')
            payload = json.loads(self.rfile.read(size))
            form = normalize(payload)
            order_id = validate_id(payload.get('orderId'))
            price = amount(payload.get('expectedPrice'), allow_zero=True)
        except (json.JSONDecodeError, UnicodeError):
            raise AccountError(400, 'Forma ma’lumotlarini tekshiring.') from None
        except ValueError as err:
            raise AccountError(400, str(err)) from None
        material = {**form, 'photo': hashlib.sha256(form['photo']).hexdigest() if form['photo'] else None}
        fingerprint = hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()
        return form, order_id, price, fingerprint

    def format_document(self, document):
        if 'multipart/form-data' in self.headers.get('Accept', ''):
            try:
                return preview_response(document)
            except (OSError, RuntimeError, ValueError) as err:
                print('Practice preview:', type(err).__name__, flush=True)
        return 'application/pdf', document

    def do_POST(self):
        try:
            if not same_origin(self):
                raise AccountError(403, 'Sahifani yangilab, qayta urinib ko‘ring.')
            store = self.get_archive()
            identity = Accounts(store).require(self)
            form, order_id, price, fingerprint = self.read_form()
            wallets = Wallets(store)
            order, balance = wallets.find_order(identity.login, order_id, fingerprint, price, form.get('exam', 'cefr'))
            accept = self.headers.get('Accept')
            image_only = accept in ('image/png', 'image/webp')
            if image_only and order is None:
                raise AccountError(409, 'Rasmni yuklashdan oldin natijani hisoblang.')
            host = os.environ.get('VERCEL_URL') if os.environ.get('VERCEL_ENV') == 'preview' else None
            catalog = SampleCatalog(store, 'https://' + host if host else SITE)
            prepared = order or prepare_order(form, catalog, price, fingerprint)
            document, url = build_report(form, store, catalog, prepared, publish=order is None)
            if image_only:
                try:
                    picture = document_image(document, accept)
                except (OSError, RuntimeError, ValueError) as err:
                    print('Practice image:', type(err).__name__, flush=True)
                    return self.error(503, 'Rasm tayyorlanmadi. Qayta urinib ko‘ring.')
                return self.send_data(200, accept, picture)
            content_type, body = self.format_document(document)
            if order is None:
                order, balance = wallets.charge(identity.login, order_id, prepared)
                if order['key'] != prepared['key']:
                    document, url = build_report(form, store, catalog, order, publish=False)
                    content_type, body = self.format_document(document)
            return self.send_data(200, content_type, body, url, balance)
        except AccountError as err:
            return self.error(err.status, str(err), err.code)
        except (Conflict, StorageError, OSError, ValueError) as err:
            print('Practice PDF:', type(err).__name__, flush=True)
            return self.error(503, 'PDF saqlanmadi. Birozdan keyin qayta urinib ko‘ring.')
