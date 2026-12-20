"""Telegram webhook for the Mini App launcher and Stars receipts."""
import hmac
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import AccountError, Accounts
from cloud_store import Conflict, PrivateStore, StorageError
from stars import Stars, invoice_fields, invoice_request
from telegram_auth import bot_api, sign_invite
from wallet import Wallets, payment_support


def handle_update(update):
    if 'pre_checkout_query' in update:
        query = update['pre_checkout_query']
        answer = {'pre_checkout_query_id': query['id'], 'ok': True}
        try:
            invoice_fields(query['from']['id'], query['invoice_payload'], query['currency'], query['total_amount'])
            settings = Wallets(PrivateStore()).settings()
            if settings['starPaymentStatus'] != 'ready':
                raise AccountError(409, 'Stars to‘lovi hozircha faol emas.')
        except AccountError as error:
            answer.update(ok=False, error_message=str(error))
        bot_api('answerPreCheckoutQuery', answer)
        return

    message = update.get('message', {})
    if 'successful_payment' in message:
        receipt = message['successful_payment']
        sender = message.get('from', {})
        login = invoice_fields(sender.get('id'), receipt['invoice_payload'], receipt['currency'], receipt['total_amount'])
        store = PrivateStore()
        Stars(Wallets(store)).credit(login, Accounts(store).referrer(login), receipt['telegram_payment_charge_id'],
                                   receipt['invoice_payload'], receipt['total_amount'])
    elif 'refunded_payment' in message:
        receipt = message['refunded_payment']
        Stars(Wallets(PrivateStore())).refund(receipt['telegram_payment_charge_id'])
    elif message.get('chat', {}).get('type') == 'private':
        direct_message(message)


APP_URL = 'https://sertifikatchi.vercel.app'


def direct_message(message):
    pieces = message.get('text', '').split(maxsplit=1)
    if not pieces:
        return
    command = pieces[0].split('@', 1)[0]
    argument = pieces[1] if len(pieces) == 2 else ''
    chat = message['chat']['id']
    if command == '/start':
        params = {}
        if re.fullmatch(r'ref_[1-9][0-9]{0,15}', argument):
            user_id = message['from']['id']
            Accounts(PrivateStore()).telegram_identity(user_id, argument)
            params['invite'] = sign_invite(user_id, argument)
        # Telegram reserves the URL fragment for signed launch data.
        stars_url = APP_URL + '/?' + urlencode({**params, 'view': 'topup-stars'})
        url = stars_url if argument == 'stars' else APP_URL + ('/?' + urlencode(params) if params else '')
        bot_api('sendMessage', {
            'chat_id': chat, 'text': 'Sertifikatchi’ni oching yoki Stars bilan balansni to‘ldiring.',
            'reply_markup': {'inline_keyboard': [
                [{'text': 'Sertifikatchi’ni ochish', 'web_app': {'url': url}}],
                [{'text': 'Stars orqali to‘ldirish', 'web_app': {'url': stars_url}}],
            ]},
        })
    elif command in ('/topup', '/balance'):
        bot_api('sendMessage', {
            'chat_id': chat, 'text': 'Summani tanlash va Stars orqali to‘lash uchun quyidagi tugmani bosing.',
            'reply_markup': {'inline_keyboard': [[{'text': 'Hisobni to‘ldirish',
                'web_app': {'url': APP_URL + '/?view=topup'}}]]},
        })
    elif command == '/stars':
        if not re.fullmatch(r'[0-9]{1,4}', argument):
            bot_api('sendMessage', {
                'chat_id': chat, 'text': 'Summani kiriting. Masalan, 50 ⭐ uchun /stars 50 yozing.',
                'reply_markup': {'inline_keyboard': [
                    [{'text': 'Stars bilan to‘ldirish', 'web_app': {'url': APP_URL + '/?view=topup-stars'}}],
                ]},
            })
            return
        store = PrivateStore()
        accounts = Accounts(store)
        try:
            user_id = message['from']['id']
            fields, _ = invoice_request(Wallets(store).settings(), f'tg:{user_id}', int(argument))
            accounts._limit('invoice', f'tg:{user_id}', 20)
            login = f'tg:{user_id}'
            if not accounts.exists(login):
                accounts.telegram_identity(user_id, '')
            bot_api('sendInvoice', {**fields, 'chat_id': chat})
        except AccountError as error:
            if error.status == 503:
                raise
            bot_api('sendMessage', {'chat_id': chat, 'text': str(error)})
    elif command == '/paysupport':
        support = payment_support(Wallets(PrivateStore()).settings())
        text = 'To‘lov bo‘yicha yordam: ' + support if support else 'Stars to‘lovi hozircha ochilmagan.'
        bot_api('sendMessage', {'chat_id': chat, 'text': text})


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        expected = os.environ.get('TELEGRAM_WEBHOOK_SECRET', '')
        received = self.headers.get('X-Telegram-Bot-Api-Secret-Token', '')
        if not expected or not hmac.compare_digest(expected, received):
            return self.send_error(403)
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 262144:
                return self.send_error(400)
            handle_update(json.loads(self.rfile.read(length)))
        except (ValueError, TypeError, KeyError):
            return self.send_error(400)
        except (AccountError, Conflict, StorageError, OSError):
            return self.send_error(503)
        self.send_response(200)
        self.end_headers()

