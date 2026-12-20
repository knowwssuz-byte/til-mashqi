"""Create and publish a marked CEFR or IELTS practice PDF with a QR link."""
import base64
import hashlib
import unicodedata
import io
import json
import re
import secrets
import os
import sys

from datetime import date
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import AccountError, Accounts, same_origin
from cert_config import SITE, new_key, pdf_url
from cloud_store import Conflict, PrivateStore, StorageError
from report import page_image, prepare_photo
from practice_sample import specimen
import exercise_templates as templates
from samples import SampleCatalog
from wallet import Wallets, amount, now, validate_id

MAX_REQUEST_BYTES = 1_000_000
MAX_PREVIEW_RESPONSE_BYTES = 4_200_000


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
    # Only retain fields displayed on the anonymous score sheet.
    return dict(exam=exam, scores=scores, issued=start.isoformat())


def prepare_order(form, catalog, price, fingerprint):
    order = dict(key=new_key(), origin=catalog.origin, price=price,
                 fingerprint=fingerprint, at=now(), exam=form['exam'])
    if hasattr(catalog,'store'):
        order['exerciseTemplate'] = templates.current(catalog.store,form['exam'])[0]['revision']
    return order


def public_fields(data, form):
    """An explicit opt-in is required for each immutable, public copy."""
    if not isinstance(data, dict) or data.get('consent') is not True:
        raise ValueError('Ochiq ulashishni tasdiqlang.')
    band = form['exam'] == 'ielts'
    names = data.get('names')
    if not isinstance(names, list) or len(names) != (2 if band else 3):
        raise ValueError('Ism va familiyani tekshiring.')
    cleaned = []
    for i, name in enumerate(names):
        if not isinstance(name, str):
            raise ValueError('Ismni tekshiring.')
        name = unicodedata.normalize('NFC', ' '.join(name.split()))
        if ((i < 2 or name) and not any(c.isalpha() for c in name)) or len(name)>55 or any(
                not c.isalpha() and not unicodedata.category(c).startswith('M')
                and c not in " .-’‘ʻʼ'" for c in name):
            raise ValueError('Ismni tekshiring.')
        cleaned.append(name)
    code = data.get('id','')
    if not isinstance(code,str) or (code and not re.fullmatch('[A-Z]{2}[0-9]{7}',code)):
        raise ValueError('ID noto‘g‘ri.')
    code = code[:2]+' '+code[2:] if code else ''
    first,last,*rest = cleaned
    if band:
        birth = data.get('birth')
        if not isinstance(birth,str) or data.get('sex') not in ('M','F'):
            raise ValueError('Sanani va jinsni tekshiring.')
        day = date.fromisoformat(birth)
        if not 1900 <= day.year or day > min(date.today(),date.fromisoformat(form['issued'])):
            raise ValueError('Sanani tekshiring.')
        rows = [last,first,code,day.strftime('%d.%m.%Y'),data['sex']]
    else:
        # Older clients only had consent for a masked number.
        if code and data.get('shareFullNumber') is not True:
            code = code[:3]+'•••••'+code[-2:]
        rows = [code,last,first,*rest]
    photo = data.get('photo','')
    if not isinstance(photo,str) or len(photo)>800000:
        raise ValueError('Portretni tekshiring.')
    return dict(rows=rows,photo=prepare_photo(base64.b64decode(photo,validate=True)) if photo else None)


def build_report(form, store, catalog, order, *, publish, personal=None):
    url = pdf_url(order['origin'], order['key'])
    if not publish:
        document = store.read_pdf(order['key'])
        if document is None:
            raise StorageError('Published practice PDF could not be read.')
        return document, url
    background = templates.read_template(store,form['exam'],order.get('exerciseTemplate','builtin'))
    document = specimen(form,url,personal,background,order.get('originalKey',order['key']))
    if store.publish_pdf(order['key'], document) != document:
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
        fingerprint = hashlib.sha256(json.dumps(form, sort_keys=True).encode()).hexdigest()
        return form, order_id, price, fingerprint, payload.get('publicCopy')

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
            form, order_id, price, fingerprint, copy = self.read_form()
            wallets = Wallets(store)
            order, balance = wallets.find_order(identity.login, order_id, fingerprint, price, form.get('exam', 'cefr'))
            accept = self.headers.get('Accept')
            image_only = accept in ('image/png', 'image/webp')
            if image_only and order is None:
                raise AccountError(409, 'Rasmni yuklashdan oldin natijani hisoblang.')
            host = os.environ.get('VERCEL_URL') if os.environ.get('VERCEL_ENV') == 'preview' else None
            catalog = SampleCatalog(store, 'https://' + host if host else SITE)
            if copy is not None:
                # Reuse the authenticated purchase, never charge or replace any old link.
                if not order or image_only:
                    return self.error(409,'Avval PDF namunasini tayyorlang.')
                try:
                    personal = public_fields(copy,form)
                except ValueError:
                    return self.error(400,'Ism, sana, ID va ulashish roziligini tekshiring.')
                # Bound publicly saved editions independently of login and checkout.
                Accounts(store)._limit('sample-share', identity.login, 20)
                edition = dict(order,key=new_key(),origin=catalog.origin,originalKey=order["key"])
                document,url = build_report(form,store,catalog,edition,publish=True,personal=personal)
                return self.send_data(200,*self.format_document(document),url,balance)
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
