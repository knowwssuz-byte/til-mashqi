"""Same-origin admin API and public sample delivery for Vercel and local polling."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from contextlib import contextmanager
import httpx
from http.cookies import SimpleCookie, CookieError
from urllib.parse import parse_qs, unquote, urlsplit

from card_trial import card_number, set_card
from chat_admin import admin_id, set_admin_id
from cloud_store import Conflict, StorageError
from samples import BUILTIN, MAX_UPLOAD, VERSION, InvalidSample, SampleCatalog
from statistics_cefr import summarize
from payments import Payments
from wallet import WalletError

COOKIE = 'testgabot_admin'
TTL = 8 * 3600


def config():
    value = os.environ.get('TESTGABOT_ADMIN_AUTH','')
    if not re.fullmatch(r'[0-9a-f]{64}:[0-9a-f]{64}',value):
        return None
    verifier, signing_key = value.split(':')
    return verifier, bytes.fromhex(signing_key)


def session_value(key):
    payload = f'{int(time.time()) + TTL}.{secrets.token_hex(12)}'
    return payload+'.'+hmac.new(key,payload.encode(),hashlib.sha256).hexdigest()


def session_valid(raw, key):
    try:
        jar = SimpleCookie()
        jar.load(raw)
        expires, nonce, mac = jar[COOKIE].value.split('.')
        if not re.fullmatch(r'[0-9]{10,12}',expires) or not re.fullmatch(r'[0-9a-f]{24}',nonce):
            return False
        expected = hmac.new(key,f'{expires}.{nonce}'.encode(),hashlib.sha256).hexdigest()
        return int(time.time()) < int(expires) <= int(time.time()) + TTL and hmac.compare_digest(expected,mac.encode('ascii').decode())
    except (CookieError,KeyError,ValueError,UnicodeError):
        return False


class AdminRoutes:
    test_server = False

    def json_result(self, status, obj, extra=()):
        self.send_content(status,'application/json; charset=utf-8',json.dumps(obj,ensure_ascii=False).encode(),extra=extra)

    def admin_error(self, status, message):
        return self.json_result(status,{'error':message})

    def public_sample(self, kind, version=None):
        catalog = SampleCatalog(self.get_archive(), self.site_origin())
        if kind not in ('pdf','cover') or (version not in (None,BUILTIN) and not VERSION.fullmatch(version)):
            return self.error_message(404,'Namuna topilmadi.')
        try:
            asset = 'show.pdf' if kind == 'pdf' else 'cover.webp'
            raw = catalog.current_example(asset) if version is None else catalog.asset(version,asset)
        except FileNotFoundError:
            return self.error_message(404,'Namuna topilmadi.')
        if kind == 'cover':
            return self.send_content(200,'image/webp',raw)
        return self.send_content(200,'application/pdf',raw,extra=[('Content-Disposition','inline; filename="CEFR_namuna.pdf"')])

    def set_session(self, token, age):
        secure = '; Secure' if self.site_origin().startswith('https://') else ''
        return [('Set-Cookie',f'{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{secure}')]

    @contextmanager
    def telegram_client(self):
        from bot import Telegram
        token = os.environ.get('BOT_TOKEN','')
        if not token:
            raise RuntimeError('Telegram connection is unavailable.')
        with httpx.Client(timeout=httpx.Timeout(9, connect=4)) as client:
            yield Telegram(token,client)

    def payment_action(self, payments, op, get):
        if op == 'settings' and get:
            uid = admin_id(payments)
            settings = {'admin_id':str(uid) if uid is not None else None,
                        'stars':payments.rate(), 'test_server':self.test_server}
            if self.test_server:
                settings['test_card'] = card_number(payments)
            return self.json_result(200,settings)
        if op == 'payments' and get:
            return self.json_result(200,payments.dashboard())
        if op == 'tickets' and get:
            return self.json_result(200,{'tickets':payments.tickets()})
        if get or self.headers.get_content_type() != 'application/json':
            return self.admin_error(405,'Bu amal uchun tasdiqlangan so‘rov kerak.')
        raw = self.read_body(8192)
        if raw is None:
            return
        try:
            data = json.loads(raw)
            if not isinstance(data,dict): raise ValueError()
        except (ValueError,UnicodeError):
            return self.admin_error(400,'So‘rovni tekshirib, qayta urining.')
        if op in ('wallet-lookup', 'wallet-credit'):
            uid = data.get('uid')
            if not isinstance(uid, str) or not re.fullmatch(r'[0-9]{1,16}', uid):
                return self.admin_error(422,'Telegram ID raqamini kiriting.')
            uid = int(uid)
            if op == 'wallet-credit':
                account = payments.wallet.manual_credit(uid, data.get('request_id'),
                                                        data.get('amount'), data.get('reason'))
            else:
                account = payments.wallet.account(uid)
            history = sorted((row for row in account['entries'].values() if row['kind'] == 'admin_credit'),
                             key=lambda row: row['at'], reverse=True)[:10]
            return self.json_result(200, {'uid':str(uid), 'balance':account['balance'], 'credits':history})
        if op == 'telegram-admin':
            if 'admin_id' not in data or 'previous_admin_id' not in data:
                return self.admin_error(400,'Admin ID maydoni yetishmayapti. Sahifani yangilang.')
            try:
                uid = set_admin_id(payments,data['admin_id'],data['previous_admin_id'])
            except ValueError as err:
                return self.admin_error(422,str(err))
            return self.json_result(200,{'admin_id':str(uid) if uid is not None else None})
        if op == 'test-card':
            if not self.test_server:
                return self.admin_error(404,'Amal topilmadi.')
            if 'previous_card' not in data:
                return self.admin_error(400,'Sahifani yangilang.')
            try:
                number = set_card(payments,data.get('number'),data['previous_card'])
            except ValueError as err:
                return self.admin_error(422,str(err))
            return self.json_result(200,{'test_card':number})
        if op == 'rate':
            try:
                stars = payments.set_rate(data.get('stars'),data.get('previous_stars'))
            except WalletError as err:
                return self.admin_error(422,str(err))
            return self.json_result(200,{'stars':stars})
        if op not in ('decision','reply'):
            return self.admin_error(405,'Bu amal uchun so‘rov turi noto‘g‘ri.')
        with self.telegram_client() as api:
            if op == 'decision':
                receipt = payments.decide(data.get('id'),data.get('decision'),api)
                return self.json_result(200,{'id':receipt['id'], 'state':receipt['state']})
            if op == 'reply':
                uid = data.get('uid')
                payments.wallet.path(uid)
                payments.reply(uid,data.get('at'),data.get('message'),api)
                return self.json_result(200,{'ok':True})
        return self.admin_error(404,'Amal topilmadi.')

    def serve_admin(self):
        path = urlsplit(self.path)
        query = parse_qs(path.query)
        val = lambda name, default='': query.get(name,[default])[0]
        get = self.command in ('GET','HEAD')
        if get:
            if path.path in ('/namuna.pdf','/namuna.webp') or val('asset'):
                return self.public_sample(val('asset') or ('pdf' if path.path.endswith('.pdf') else 'cover'),val('v') or None)
            if path.path.startswith('/s/'):
                return self.public_sample('pdf',path.path[3:])
        credentials = config()
        if not credentials:
            return self.admin_error(503,'Admin kirishi hali sozlanmagan.')
        op = val('op','info')
        if not get:
            origin = urlsplit(self.headers.get('Origin',''))
            allowed = {urlsplit(self.site_origin()).netloc, self.headers.get('Host','')}
            if self.headers.get('X-Admin-Request') != '1' or origin.netloc not in allowed or origin.scheme not in ('http','https'):
                return self.admin_error(403,'Sahifani yangilab, yana urinib ko‘ring.')
        if op == 'login' and not get:
            if self.headers.get_content_type() != 'application/json':
                return self.admin_error(415,'Kirish so‘rovi noto‘g‘ri.')
            content = self.read_body(1024)
            if content is None: return
            try:
                password = json.loads(content)['password']
                if not isinstance(password,str): raise ValueError()
            except (KeyError,TypeError,ValueError,UnicodeError):
                return self.admin_error(400,'Parolni kiriting.')
            if not hmac.compare_digest(hashlib.sha256(password.encode()).hexdigest(),credentials[0]):
                return self.admin_error(401,'Parol noto‘g‘ri. Qayta urinib ko‘ring.')
            return self.json_result(200,{'ok':True},self.set_session(session_value(credentials[1]),TTL))
        if not session_valid(self.headers.get('Cookie',''),credentials[1]):
            return self.admin_error(401,'Admin paroli bilan kiring.')
        if op == 'logout' and not get:
            return self.json_result(200,{'ok':True},self.set_session('',0))
        if op == 'session' and get:
            return self.json_result(200, {'ok':True})
        store = self.get_archive()
        if op in ('settings','telegram-admin','test-card','payments','tickets','rate','decision','reply','wallet-lookup','wallet-credit'):
            return self.payment_action(Payments(store,self.bot_identity()),op,get)
        catalog = SampleCatalog(store,self.site_origin())
        if get and op == 'stats':
            days = val('days','7')
            if days not in ('7','30'): return self.admin_error(400,'Davrni tanlang.')
            return self.json_result(200,summarize(store,self.bot_identity(),int(days)))
        if get and op == 'info':
            return self.json_result(200,catalog.current()[0])
        if not get and op in ('preview','publish'):
            mode = val('mode')
            if mode not in ('sample','blank') or self.headers.get_content_type() != 'application/pdf':
                return self.admin_error(415,'PDF fayl va foydalanish turini tanlang.')
            raw = self.read_body(MAX_UPLOAD)
            if raw is None: return
            candidate = catalog.prepare(raw, mode)
            if op == 'preview':
                return self.send_content(200,'image/webp',candidate[3])
            state = catalog.publish(candidate,mode,unquote(self.headers.get('X-File-Name','CEFR.pdf')),
                                    self.headers.get('X-Revision',''))
            return self.json_result(200,state)
        return self.admin_error(404,'Amal topilmadi.')

    def read_body(self, limit):
        try:
            length = int(self.headers.get('Content-Length','0'))
        except ValueError:
            length = 0
        if not 0 < length <= limit:
            self.admin_error(413,'Fayl hajmi 4 MB gacha bo‘lishi kerak.' if limit == MAX_UPLOAD else 'So‘rov hajmi noto‘g‘ri.')
            return None
        data = self.rfile.read(length)
        if len(data) != length:
            self.admin_error(400,'Yuklash tugallanmadi. Qayta urinib ko‘ring.')
            return None
        return data

    def guarded_admin(self):
        try:
            return self.serve_admin()
        except WalletError as exc:
            return self.admin_error(409,str(exc))
        except InvalidSample as exc:
            return self.admin_error(422,str(exc))
        except Conflict:
            return self.admin_error(409,'Ma’lumot boshqa oynada yangilangan. Ro‘yxatni yangilab, yana urining.')
        except (StorageError,OSError,RuntimeError,ValueError,KeyError,httpx.HTTPError) as exc:
            print('Admin request:',type(exc).__name__,flush=True)
            return self.admin_error(503,'Aloqa vaqtincha uzildi. Ro‘yxatni yangilang va kerak bo‘lsa amalni takrorlang.')
        except Exception as exc:
            from bot import TelegramError
            if not isinstance(exc,TelegramError):
                raise
            return self.admin_error(502,'Telegram amalni hali tasdiqlamadi. Holatni yangilab, yana urining.')
