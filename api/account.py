"""Sign-in, profile, and balance endpoints for Freeget."""
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from accounts import AccountError, Accounts, normalize_login, password_bytes, same_origin, session_header
from certificate_http import PdfHandler
from cloud_store import Conflict, PrivateStore, StorageError
from wallet import Wallets


class handler(PdfHandler):
    def get_archive(self):
        return PrivateStore()

    def respond(self, status, obj, extra=()):
        self.send_content(status, 'application/json; charset=utf-8',
                          json.dumps(obj, ensure_ascii=False).encode(), extra=extra)

    def json_body(self):
        if self.headers.get_content_type() != 'application/json':
            raise AccountError(415, 'So‘rov shaklini tekshiring.')
        size = int(self.headers.get('Content-Length', '0'))
        if not 0 < size <= 8192:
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
            identity, token, age = auth.register(login, password)
        else:
            identity, token, age = auth.login(login, password)
        return self.respond(200, {'account': wallets.header(identity)}, [session_header(self, token, age)])

    def handle_get(self, op, auth, wallets):
        if op == 'me':
            identity = auth.current(self)
            return self.respond(200, {'account': wallets.header(identity) if identity else None})
        identity = auth.require(self, admin=op in ('settings', 'topups'))
        if op == 'wallet':
            return self.respond(200, wallets.details(identity))
        if op == 'settings':
            return self.respond(200, wallets.settings())
        if op == 'topups':
            return self.respond(200, wallets.topups())
        raise AccountError(404, 'Bo‘lim topilmadi.')

    def handle_post(self, op, auth, wallets):
        if not same_origin(self):
            raise AccountError(403, 'Sahifani yangilab, qayta urinib ko‘ring.')
        body = self.json_body()
        if op in ('login', 'register'):
            return self.authenticate(op, auth, wallets, body)
        if op == 'logout':
            auth.logout(self)
            return self.respond(200, {'ok': True}, [session_header(self)])
        identity = auth.require(self, admin=op in ('settings', 'topup-decision', 'credit'))
        if op == 'password':
            current = password_bytes(body.get('current'))
            replacement = password_bytes(body.get('replacement'), new=True)
            identity, token, age = auth.change_password(identity, current, replacement)
            return self.respond(200, {'account': wallets.header(identity)}, [session_header(self, token, age)])
        if op == 'topup':
            return self.respond(201, wallets.request_topup(identity.login, body))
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
