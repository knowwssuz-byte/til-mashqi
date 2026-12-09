"""Freeget credentials and revocable sessions in the existing private store."""
import hashlib
import hmac
import os
import re
import secrets
import time
from http.cookies import CookieError, SimpleCookie
from typing import NamedTuple

from cloud_store import Conflict

ADMIN = 'admin'
COOKIE = 'freeget_session'
USER_AGE = 7 * 24 * 3600
ADMIN_AGE = 8 * 3600
USERNAME = re.compile(r'[a-z0-9_]{3,32}\Z')
SESSION_TOKEN = re.compile(r'[A-Za-z0-9_-]{43}\Z')


class AccountError(Exception):
    def __init__(self, status, message, code=None):
        super().__init__(message)
        self.status, self.code = status, code

    def payload(self):
        return {'error': str(self), 'code': self.code}


class Identity(NamedTuple):
    login: str
    epoch: str

    @property
    def admin(self):
        return self.login == ADMIN


def data_path(name):
    scope = 'preview/v1' if os.environ.get('VERCEL_ENV') == 'preview' else 'v1'
    return f'freeget/{scope}/{name}'


def update_record(store, path, empty, operation):
    """Apply a change with bounded, jittered retries for concurrent Blob writes."""
    for attempt in range(12):
        current, tag = store.read(path)
        current = empty() if current is None else current
        changed, result = operation(current)
        if not changed:
            return result
        try:
            store.put(path, current, tag)
            return result
        except Conflict:
            if attempt == 11:
                raise
            # Concurrent sign-ins can update the same rate-limit record.
            # Back off long enough for the winning request to finish.
            delay_ms = min(40 * (2 ** min(attempt, 4)), 640)
            time.sleep((delay_ms + secrets.randbelow(80)) / 1000)


def normalize_login(value):
    login = value.strip().lower() if isinstance(value, str) and len(value) <= 64 else ''
    if not USERNAME.fullmatch(login):
        raise AccountError(400, 'Login uchun 3–32 ta lotin harfi, raqam yoki pastki chiziq kiriting.')
    return login


def password_bytes(value, *, new=False):
    minimum, maximum = (15, 128) if new else (1, 160)
    if not isinstance(value, str) or not minimum <= len(value) <= maximum:
        if new:
            raise AccountError(400, 'Parol 15–128 belgidan iborat bo‘lsin.')
        raise AccountError(400, 'Parolni kiriting.')
    try:
        return value.encode('utf-8')
    except UnicodeError:
        raise AccountError(400, 'Paroldagi belgilarni tekshiring.') from None


def derive_password(password, salt):
    return hashlib.scrypt(password, salt=salt, n=2**15, r=8, p=3, maxmem=48 * 1024 * 1024, dklen=32)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f'{salt.hex()}:{derive_password(password, salt).hex()}'


def verify_password(password, encoded):
    if encoded is None:
        derive_password(password, bytes(16))
        return False
    salt, expected = encoded.split(':', 1)
    return hmac.compare_digest(derive_password(password, bytes.fromhex(salt)).hex(), expected)


def admin_config():
    value = os.environ.get('TESTGABOT_ADMIN_AUTH', '')
    if not re.fullmatch(r'[0-9a-f]{64}:[0-9a-f]{64}', value):
        return None
    verifier, _ = value.split(':', 1)
    return verifier, hashlib.sha256(value.encode('ascii')).hexdigest()


def user_path(login):
    return data_path(f'users/{login}.json')


def session_path(token):
    return data_path(f'sessions/{hashlib.sha256(token.encode("ascii")).hexdigest()}.json')


def is_https(request):
    return os.environ.get('VERCEL') == '1' or request.headers.get('X-Forwarded-Proto') == 'https'


def same_origin(request, header='X-Freeget-Request'):
    host = request.headers.get('Host')
    scheme = 'https' if is_https(request) else 'http'
    return bool(host and request.headers.get(header) == '1'
                and request.headers.get('Origin') == f'{scheme}://{host}')


def cookie_token(request):
    try:
        jar = SimpleCookie(request.headers.get('Cookie', ''))
        token = jar[COOKIE].value
    except (CookieError, KeyError):
        return None
    return token if SESSION_TOKEN.fullmatch(token) else None


def session_header(request, token='', age=0):
    secure = '; Secure' if is_https(request) else ''
    return ('Set-Cookie', f'{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{secure}')


class Accounts:
    def __init__(self, store):
        self.store = store

    def exists(self, login):
        if login == ADMIN:
            return admin_config() is not None
        return self.store.read(user_path(login))[0] is not None

    def telegram_identity(self, user_id, start):
        login = f'tg:{user_id}'
        invited = re.fullmatch(r'ref_([1-9][0-9]{0,15})', start)
        referrer = f'tg:{invited[1]}' if invited else None
        if referrer == login or (referrer and not self.exists(referrer)):
            referrer = None

        def create(record):
            if record:
                return False, record
            record.update(epoch=secrets.token_hex(16), telegram=True, referrer=referrer)
            return True, record

        account = update_record(self.store, user_path(login), dict, create)
        return Identity(login, account['epoch'])

    def telegram(self, user_id, start):
        return self._issue(self.telegram_identity(user_id, start))

    def referrer(self, login):
        record, _ = self.store.read(user_path(login))
        return record.get('referrer') if record else None

    def _issue(self, identity):
        age = ADMIN_AGE if identity.admin else USER_AGE
        token = secrets.token_urlsafe(32)
        self.store.put(session_path(token), {
            'login': identity.login, 'epoch': identity.epoch, 'expires': int(time.time()) + age,
        })
        return identity, token, age

    def _limit(self, bucket, key, limit):
        stamp = int(time.time()) // 600
        secret = os.environ.get('TESTGABOT_ADMIN_AUTH', '')
        bucket_key = hmac.new(secret.encode(), key.encode(), hashlib.sha256).hexdigest()

        def count(record):
            attempts = record.get('attempts', 0) if record.get('window') == stamp else 0
            if attempts >= limit:
                raise AccountError(429, 'Urinishlar ko‘payib ketdi. Birozdan keyin qayta urinib ko‘ring.')
            record.update(window=stamp, attempts=attempts + 1)
            return True, None

        update_record(self.store, data_path(f'rate/{bucket}/{bucket_key}.json'), dict, count)

    def access_limit(self, request, operation, login):
        if os.environ.get('VERCEL') == '1':
            address = request.headers.get('X-Forwarded-For', '').split(',')[0].strip()
        else:
            address = request.client_address[0]
        self._limit('client', (address or 'client')[:64], 35)
        if operation == 'login':
            self._limit('login', login, 10)

    def register(self, login, password, referral=None):
        if login == ADMIN or self.exists(login):
            raise AccountError(409, 'Bu login band. Boshqa login tanlang.')
        if not isinstance(referral, str) or not USERNAME.fullmatch(referral) or referral in (login, ADMIN):
            referral = None
        if referral and not self.exists(referral):
            referral = None
        epoch = secrets.token_hex(16)
        try:
            self.store.put(user_path(login), {'password': hash_password(password), 'epoch': epoch,
                                              'referrer': referral})
        except Conflict:
            raise AccountError(409, 'Bu login band. Boshqa login tanlang.') from None
        return self._issue(Identity(login, epoch))

    def login(self, login, password):
        if login == ADMIN:
            credentials = admin_config()
            if credentials and hmac.compare_digest(hashlib.sha256(password).hexdigest(), credentials[0]):
                return self._issue(Identity(login, credentials[1]))
        else:
            account, _ = self.store.read(user_path(login))
            if verify_password(password, account['password'] if account else None):
                return self._issue(Identity(login, account['epoch']))
        raise AccountError(401, 'Login yoki parol xato.')

    def current(self, request):
        token = cookie_token(request)
        if not token:
            return None
        session, _ = self.store.read(session_path(token))
        if not session or session['expires'] <= time.time():
            return None
        identity = Identity(session['login'], session['epoch'])
        if identity.admin:
            credentials = admin_config()
            epoch = credentials[1] if credentials else None
        else:
            account, _ = self.store.read(user_path(identity.login))
            epoch = account['epoch'] if account else None
        return identity if epoch and hmac.compare_digest(identity.epoch, epoch) else None

    def require(self, request, *, admin=False):
        identity = self.current(request)
        if identity is None:
            raise AccountError(401, 'Avval hisobingizga kiring.', 'sign-in')
        if admin and not identity.admin:
            raise AccountError(403, 'Bu bo‘lim admin hisobi uchun.')
        return identity

    def logout(self, request):
        token = cookie_token(request)
        if token:
            def revoke(record):
                if not record or not record['expires']:
                    return False, None
                record['expires'] = 0
                return True, None

            update_record(self.store, session_path(token), dict, revoke)

    def change_password(self, identity, current, replacement):
        if identity.admin or identity.login.startswith('tg:'):
            raise AccountError(403, 'Bu hisobda parolni shu sahifadan o‘zgartirib bo‘lmaydi.')
        self._limit('password', identity.login, 10)
        account, _ = self.store.read(user_path(identity.login))
        if not account or not verify_password(current, account['password']):
            raise AccountError(400, 'Joriy parol xato.')
        encoded, epoch = hash_password(replacement), secrets.token_hex(16)

        def replace(record):
            if record.get('epoch') != identity.epoch:
                raise AccountError(401, 'Hisobingizga qayta kiring.', 'sign-in')
            record.update(password=encoded, epoch=epoch)
            return True, None

        update_record(self.store, user_path(identity.login), dict, replace)
        return self._issue(Identity(identity.login, epoch))
