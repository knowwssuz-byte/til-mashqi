"""Verify Telegram Mini App sessions and call this project's Bot API."""
import hashlib
import hmac
import json
import os
import re
import time
from urllib.parse import parse_qsl
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from accounts import AccountError


def bot_token():
    value = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
    if not re.fullmatch(r'[0-9]+:[\w-]{30,70}', value):
        raise AccountError(503, 'Telegram ulanishi sozlanmagan.')
    return value


def payment_token_ready():
    try:
        token = bot_token()
    except AccountError:
        return False
    # This credential was shared in chat. Keep payment operations disabled until rotation.
    exposed = '9f5f60ed7cba411fa0cf8c1368046ae7de6b061b0ffa1a151640ae13bc52ac42'
    return not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), exposed)


def telegram_user(raw):
    if not isinstance(raw, str) or not 0 < len(raw) < 8000:
        raise AccountError(401, 'Freeget’ni Telegram bot ichidan oching.')
    try:
        fields = parse_qsl(raw, strict_parsing=True, max_num_fields=24)
        data = dict(fields)
        if len(data) != len(fields):
            raise ValueError
        signature = data.pop('hash')
        signed = '\n'.join(f'{key}={value}' for key, value in sorted(data.items()))
        key = hmac.digest(b'WebAppData', bot_token().encode(), 'sha256')
        expected = hmac.digest(key, signed.encode(), 'sha256').hex()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        age = time.time() - int(data['auth_date'])
        user_id = json.loads(data['user'])['id']
        if not -30 <= age <= 600 or type(user_id) is not int or not 0 < user_id < 2**52:
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise AccountError(401, 'Telegram seansi tasdiqlanmadi. Ilovani qayta oching.') from None
    return user_id, data.get('start_param', '')


def sign_invite(user_id, referral):
    value = f'{user_id}:{referral}:{int(time.time())}'
    signature = hmac.digest(bot_token().encode(), ('freeget-invite:' + value).encode(), 'sha256').hex()
    return f'{value}:{signature}'


def verify_invite(user_id, invite):
    if not isinstance(invite, str):
        return ''
    match = re.fullmatch(r'([1-9][0-9]{0,15}):(ref_[1-9][0-9]{0,15}):([0-9]{10}):([a-f0-9]{64})', invite)
    if not match or int(match[1]) != user_id or not 0 <= time.time() - int(match[3]) < 86400 * 7:
        return ''
    value, signature = invite.rsplit(':', 1)
    expected = hmac.digest(bot_token().encode(), ('freeget-invite:' + value).encode(), 'sha256').hex()
    return match[2] if hmac.compare_digest(signature, expected) else ''


def referral_link(login):
    bot = (os.environ.get('TELEGRAM_BOT_USERNAME') or 'srtificatchi_bot').strip().lstrip('@')
    if not re.fullmatch(r'[a-zA-Z0-9_]{5,32}', bot):
        return ''
    return f'https://t.me/{bot}?start=ref_{login.split(":")[1]}'


def bot_api(method, payload):
    request = Request(f'https://api.telegram.org/bot{bot_token()}/{method}',
                      json.dumps(payload).encode(), {'Content-Type': 'application/json'})
    try:
        with urlopen(request, timeout=7) as response:
            result = json.load(response)
        if result.get('ok'):
            return result['result']
    except HTTPError as error:
        print('Freeget Telegram:', method, error.code, flush=True)
        if error.code in (401, 404):
            raise AccountError(503, 'Bot tokeni Telegram tomonidan qabul qilinmadi.') from None
        if error.code == 429:
            raise AccountError(429, 'So‘rovlar ko‘paydi. Birozdan keyin qayta urining.') from None
    except (OSError, ValueError, KeyError) as error:
        print('Freeget Telegram:', method, type(error).__name__, flush=True)
    raise AccountError(503, 'Telegram so‘roviga javob kelmadi. Qayta urinib ko‘ring.')

_webhook_verified_at = 0.0


def ensure_payment_webhook():
    global _webhook_verified_at
    if os.environ.get('VERCEL_ENV') != 'production' or time.monotonic() < _webhook_verified_at:
        return
    secret = os.environ.get('TELEGRAM_WEBHOOK_SECRET')
    if not secret:
        raise AccountError(503, 'Bot webhook siri hali sozlanmagan.')
    url = 'https://sertifikatchi.vercel.app/api/telegram'
    info = bot_api('getWebhookInfo', {})
    updates = info.get('allowed_updates')
    if (info.get('url') != url or '403' in info.get('last_error_message', '')
            or updates and not {'message', 'pre_checkout_query'}.issubset(updates)):
        bot_api('setWebhook', {'url': url, 'secret_token': secret,
                               'allowed_updates': ['message', 'pre_checkout_query']})
    _webhook_verified_at = time.monotonic() + 3600
