"""Sign-in, profile, and balance endpoints for Freeget."""
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from accounts import AccountError, Accounts, cookie_token, normalize_login, password_bytes, same_origin, session_header
from certificate_http import PdfHandler
from cloud_store import StorageDenied, Conflict, PrivateStore, StorageError
from wallet import Wallets, validate_id, payment_support, card_ready
from stars import Stars, invoice_request, invoice_status
from receipts import save_receipt
from presence import heartbeat, statuses
from telegram_auth import ensure_payment_webhook, bot_api, referral_link, telegram_user, verify_invite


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
        if op == 'payment-support':
            settings = wallets.read()['settings']
            return self.respond(200, {'contact': payment_support(settings), 'cardReady': card_ready(settings)})
        if op == 'me':
            identity = auth.current(self)
            return self.respond(200, {'account': wallets.header(identity) if identity else None})
        identity = auth.require(self, admin=op in ('settings', 'topups', 'payouts', 'topup-receipt', 'users', 'online'))
        if op in ('users', 'online'):
            return self.respond(200, statuses(wallets.store, directory=op == 'users'))
        if op in ('wallet', 'referral', 'referral-qr'):
            if identity.admin and op != 'wallet':
                raise AccountError(403, 'Referal bo‘limi foydalanuvchilar uchun.')
            link = (referral_link(identity.login) if identity.login.startswith('tg:') else
                    'https://sertifikatchi.vercel.app/?' + urlencode({'ref': identity.login}))
            if op == 'referral-qr':
                if not link:
                    raise AccountError(409, 'Havola mavjud emas.')
                from referrals import qr_png
                return self.send_content(200, 'image/png', qr_png(link))
            details = wallets.details(identity, referral=op == 'referral')
            if not identity.admin:
                details['referralLink'] = link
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
        identity = auth.require(self, admin=op in ('settings', 'topup-decision', 'credit', 'telegram-credit', 'payout-decision', 'referral-percent'))
        if op == 'presence':
            heartbeat(wallets.store, identity, body)
            return self.respond(200, {'ok': True})
        if op == 'referral-percent':
            return self.respond(200, wallets.set_referral_percent(body))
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
            invoice_fields, reference = invoice_request(wallets.settings(), identity.login, body.get('stars'))
            auth._limit('invoice', identity.login, 20)
            ensure_payment_webhook()
            invoice = bot_api('createInvoiceLink', invoice_fields)
            return self.respond(200, {'invoice': invoice, 'reference': reference})
        if op == 'topup':
            wallets.check_transfer(identity.login, body, wallets.read()['settings'])
            auth._limit('card', identity.login, 10)
            receipt = save_receipt(wallets.store, identity.login, validate_id(body.get('id')), body.get('receipt'))
            record = wallets.request_topup(identity.login, body, receipt, auth.referrer(identity.login))
            return self.respond(201, {'id': record['id'], 'status': record['status']})
        if op == 'settings':
            return self.respond(200, wallets.set_settings(body))
        if op == 'topup-decision':
            record = wallets.decide_topup(body)
            return self.respond(200, {'id': record['id'], 'status': record['status']})
        if op == 'telegram-credit':
            return self.respond(200, wallets.telegram_credit(auth, body))
        if op == 'credit':
            return self.respond(200, wallets.credit(auth, body))
        raise AccountError(404, 'Amal topilmadi.')

    def serve(self):
        try:
            op = parse_qs(urlsplit(self.path).query).get('op', ['me'])[0]
            # Guests have no session to look up. Keep the public calculator independent of storage.
            if self.command in ("GET", "HEAD") and op == "me" and not cookie_token(self):
                return self.respond(200, {"account": None})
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
        except StorageDenied:
            print('Freeget account: storage access denied (403)', flush=True)
            return self.respond(503, {
                'code': 'storage_unavailable',
                'error': 'Hisoblar xizmati vaqtincha ishlamayapti. Parolni almashtirish shart emas. Keyinroq qayta urinib ko‘ring.'
            })
        except (StorageError, OSError) as exc:
            print('Freeget account:', type(exc).__name__, flush=True)
            return self.respond(503, {'error': 'Aloqa vaqtincha uzildi. Qayta urinib ko‘ring.'})

    do_GET = do_HEAD = do_POST = serve
