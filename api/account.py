"""Sign-in, profile, and balance endpoints for Freeget."""
import json
import secrets
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from accounts import AccountError, Accounts, normalize_login, password_bytes, same_origin, session_header
from certificate_http import PdfHandler
from cloud_store import Conflict, PrivateStore, StorageError
from wallet import Wallets, payment_support, telegram_prices, validate_id
from stars import Stars, invoice_status
from receipts import save_receipt
from telegram_auth import bot_api, referral_link, telegram_user, verify_invite


class handler(PdfHandler):
    def get_archive(self):
        return PrivateStore()

    def respond(self, status, obj, extra=()):
        self.send_content(status, 'application/json; charset=utf-8',
                          json.dumps(obj, ensure_ascii=False).encode(), extra=extra)

    def json_body(self, limit=8192):
        if self.headers.get_content_type() != 'application/json':
            raise AccountError(415, 'So‘rov shaklini tekshiring.')
        size = int(self.headers.get('Content-Length', '0'))
        if not 0 < size <= limit:
            raise AccountError(400, 'So‘rov ma’lumotlarini tekshiring.')
        payload = json.loads(self.rfile.read(size))
        if not isinstance(payload, dict):
            raise AccountError(400, 'So‘rov ma’lumotlarini tekshiring.')
        return payload

    def authenticate(self, op, auth, wallets, body):
        login = normalize_login(body.get('login'))
        password = password_bytes(body.get('password'), new=op == 'register')
        auth.access_limit(self, op, login)
        if op == 'register':
            identity, token, age = auth.register(login, password, body.get('referral'))
        else:
            identity, token, age = auth.login(login, password)
        return self.respond(200, {'account': wallets.header(identity)}, [session_header(self, token, age)])

    def handle_get(self, op, auth, wallets):
        if op == 'me':
            identity = auth.current(self)
            return self.respond(200, {'account': wallets.header(identity) if identity else None})
        identity = auth.require(self, admin=op in ('settings', 'topups', 'payouts', 'topup-receipt'))
        if op == 'wallet':
            details = wallets.details(identity)
            if details['telegram']:
                details['referralLink'] = referral_link(identity.login)
            elif not identity.admin:
                from cert_config import SITE
                details['referralLink'] = SITE + '/?' + urlencode({'ref': identity.login})
            return self.respond(200, details)
        if op == 'topup-receipt':
            query = parse_qs(urlsplit(self.path).query)
            path = wallets.topup_receipt(query.get('id', [''])[0])
            raw, _ = wallets.store.read_bytes(path) if path else (None, None)
            if raw is None:
                raise AccountError(404, 'Chek topilmadi.')
            return self.send_content(200, 'image/jpeg', raw,
                                     extra=[('Content-Disposition', 'inline; filename="chek.jpg"')])
        if op == 'star-status':
            if not identity.login.startswith('tg:'):
                raise AccountError(403, 'Bu bo‘limni Telegram ichidan oching.')
            query = parse_qs(urlsplit(self.path).query)
            return self.respond(200, {'status': invoice_status(
                wallets.read(), identity.login, query.get('ref', [''])[0])})
        if op == 'payouts':
            return self.respond(200, {'requests': Stars(wallets).payouts()})
        if op == 'settings':
            return self.respond(200, wallets.settings())
        if op == 'topups':
            return self.respond(200, wallets.topups())
        raise AccountError(404, 'Bo‘lim topilmadi.')

    def handle_post(self, op, auth, wallets):
        if not same_origin(self):
            raise AccountError(403, 'Sahifani yangilab, qayta urinib ko‘ring.')
        body = self.json_body(2_012_000 if op == 'topup' else 8192)
        if op == 'telegram':
            user_id, referral = telegram_user(body.get('initData'))
            auth._limit('telegram', str(user_id), 20)
            identity, token, age = auth.telegram(user_id, referral or verify_invite(user_id, body.get('invite')))
            return self.respond(200, {'account': wallets.header(identity)}, [session_header(self, token, age)])
        if op in ('login', 'register'):
            return self.authenticate(op, auth, wallets, body)
        if op == 'logout':
            auth.logout(self)
            return self.respond(200, {'ok': True}, [session_header(self)])
        identity = auth.require(self, admin=op in ('settings', 'topup-decision', 'credit', 'payout-decision'))
        if op == 'password':
            current = password_bytes(body.get('current'))
            replacement = password_bytes(body.get('replacement'), new=True)
            identity, token, age = auth.change_password(identity, current, replacement)
            return self.respond(200, {'account': wallets.header(identity)}, [session_header(self, token, age)])
        if op == 'star-invoice' and not identity.login.startswith('tg:'):
            raise AccountError(403, 'Bu bo‘limni Telegram ichidan oching.')
        if op == 'payout':
            return self.respond(201, {'status': Stars(wallets).request_payout(identity.login, body)})
        if op == 'payout-decision':
            return self.respond(200, {'status': Stars(wallets).decide(body)})
        if op == 'star-invoice':
            settings = wallets.settings()
            if not payment_support(settings) or not any(telegram_prices(settings)):
                raise AccountError(409, 'Stars narxi yoki to‘lov yordami hali sozlanmagan.')
            units = body.get('stars')
            if type(units) is not int or not 1 <= units <= 1000:
                raise AccountError(400, '1 dan 1000 gacha butun Stars kiriting.')
            auth._limit('invoice', identity.login, 20)
            reference = secrets.token_hex(12)
            invoice = bot_api('createInvoiceLink', {
                'title': 'Freeget balansi', 'description': f'Freeget hisobiga {units} Stars qo‘shish',
                'payload': f'topup:{identity.login[3:]}:{units}:{reference}',
                'currency': 'XTR', 'prices': [{'label': 'Freeget balansi', 'amount': units}],
            })
            return self.respond(200, {'invoice': invoice, 'reference': reference})
        if op == 'topup':
            if identity.login.startswith('tg:'):
                raise AccountError(403, 'Telegram balansi Stars orqali to‘ldiriladi.')
            auth._limit('receipt', identity.login, 12)
            receipt = save_receipt(wallets.store, identity.login, validate_id(body.get('id')), body.get('receipt'))
            referrer = auth.referrer(identity.login)
            record = wallets.request_topup(identity.login, body, receipt, referrer)
            return self.respond(201, {'id': record['id'], 'status': record['status']})
        if op == 'settings':
            return self.respond(200, wallets.set_settings(body))
        if op == 'topup-decision':
            return self.respond(200, wallets.decide_topup(body))
        if op == 'credit':
            return self.respond(200, wallets.credit(auth, body))
        raise AccountError(404, 'Amal topilmadi.')

    def serve(self):
        try:
            op = parse_qs(urlsplit(self.path).query).get('op', ['me'])[0]
            store = self.get_archive()
            auth, wallets = Accounts(store), Wallets(store)
            if self.command == 'POST':
                return self.handle_post(op, auth, wallets)
            return self.handle_get(op, auth, wallets)
        except AccountError as exc:
            return self.respond(exc.status, exc.payload())
        except (ValueError, UnicodeError):
            return self.respond(400, {'error': 'So‘rov ma’lumotlarini tekshiring.'})
        except Conflict:
            return self.respond(409, {'error': 'Hisob yangilanmoqda. Birozdan keyin qayta urinib ko‘ring.'})
        except (StorageError, OSError) as exc:
            print('Freeget account:', type(exc).__name__, flush=True)
            return self.respond(503, {'error': 'Aloqa vaqtincha uzildi. Qayta urinib ko‘ring.'})

    do_GET = do_HEAD = do_POST = serve
