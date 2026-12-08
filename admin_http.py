"""Same-origin admin API and public sample delivery for Vercel and local polling."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from http.cookies import SimpleCookie, CookieError
from urllib.parse import parse_qs, unquote, urlsplit

from cloud_store import Conflict, StorageError
from samples import BUILTIN, MAX_UPLOAD, VERSION, InvalidSample, SampleCatalog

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
        catalog = SampleCatalog(store,self.site_origin())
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
        except InvalidSample as exc:
            return self.admin_error(422,str(exc))
        except Conflict:
            return self.admin_error(409,'Ma’lumot boshqa oynada yangilangan. Ro‘yxatni yangilab, yana urining.')
        except (StorageError,OSError,RuntimeError,ValueError,KeyError) as exc:
            print('Admin request:',type(exc).__name__,flush=True)
            return self.admin_error(503,'Aloqa vaqtincha uzildi. Ro‘yxatni yangilang va kerak bo‘lsa amalni takrorlang.')
