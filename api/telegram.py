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
from stars import Stars, invoice_fields
from telegram_auth import bot_api, sign_invite
from wallet import Wallets, payment_support, telegram_prices


def handle_update(update):
    if 'pre_checkout_query' in update:
        query = update['pre_checkout_query']
        answer = {'pre_checkout_query_id': query['id'], 'ok': True}
        try:
            invoice_fields(query['from']['id'], query['invoice_payload'], query['currency'], query['total_amount'])
            settings = Wallets(PrivateStore()).settings()
            if not payment_support(settings) or not any(telegram_prices(settings)):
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
    elif message.get('chat', {}).get('type') == 'private' and message.get('text', '').split(' ', 1)[0] == '/start':
        url = 'https://sertifikatchi.vercel.app'
        start = message['text'].split(' ', 1)
        if len(start) == 2 and re.fullmatch(r'ref_[1-9][0-9]{0,15}', start[1]):
            url += '/?' + urlencode({'invite': sign_invite(message['from']['id'], start[1])})
        bot_api('sendMessage', {
            'chat_id': message['chat']['id'], 'text': 'Freeget’ni oching va mashq sertifikatini tayyorlang.',
            'reply_markup': {'inline_keyboard': [[{'text': 'Freeget’ni ochish', 'web_app': {'url': url}}]]},
        })
    elif message.get('chat', {}).get('type') == 'private' and message.get('text', '') == '/paysupport':
        support = payment_support(Wallets(PrivateStore()).settings())
        text = 'To‘lov bo‘yicha yordam: ' + support if support else 'Stars to‘lovi hozircha ochilmagan.'
        bot_api('sendMessage', {'chat_id': message['chat']['id'], 'text': text})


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
