"""Telegram Stars receipts, manual review and idempotent settlement."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

from cloud_store import Conflict
from wallet import PRICE, Wallet, WalletError, change, now, som

DEFAULT_STARS = 0
RECEIPT_ID = re.compile(r'[0-9a-f]{64}\Z')
FINAL = {'approved', 'refunded', 'rejected'}
STATUS = {'pending':'Tekshiruvda', 'unmatched':'Moslikni tekshirish kerak', 'approving':'Balansga yozilmoqda',
          'approved':'Tasdiqlandi', 'rejected':'Rad etildi', 'refunding':'Stars qaytarilmoqda', 'refunded':'Stars qaytarildi'}


def invoice_secret(token):
    return hmac.digest(token.encode(), b'testgabot-invoice-v1', 'sha256')


def quote(amount, rate):
    if type(amount) is not int or amount < 1 or type(rate) is not int or rate < 1:
        raise WalletError('Summani so‘mda, butun son bilan kiriting.')
    stars = (amount * rate + PRICE - 1) // PRICE
    if stars > 10000:
        raise WalletError(f'Bitta to‘lov uchun eng katta summa {som(10000 * PRICE // rate)}.')
    return stars


def payload_for(uid, stars, secret, credit=PRICE):
    body = f'v2.{uid}.{stars}.{credit}.{int(time.time()) + 86400}.{secrets.token_hex(8)}'
    return body + '.' + hmac.new(secret,body.encode(),hashlib.sha256).hexdigest()[:32]


def invoice_credit(payload, uid, stars, currency, secret, *, check_expiry):
    if type(uid) is not int or type(stars) is not int or currency != 'XTR' or not isinstance(payload,str):
        return None
    if not re.fullmatch(r'v[12]\.[0-9]{1,16}\.[0-9]{1,5}\.(?:[0-9]{1,10}\.)?[0-9]{10,11}\.[0-9a-f]{16}\.[0-9a-f]{32}',payload):
        return None
    fields = payload.split('.')
    if len(fields) != (6 if fields[0]=='v1' else 7):
        return None
    body,mac = payload.rsplit('.',1)
    expected = hmac.new(secret,body.encode(),hashlib.sha256).hexdigest()[:32]
    credit = PRICE if fields[0]=='v1' else int(fields[3])
    if (not hmac.compare_digest(mac,expected) or int(fields[1])!=uid or int(fields[2])!=stars
            or not 1 <= stars <= 10000 or not 1 <= credit <= PRICE*10000
            or (check_expiry and int(fields[-3])<time.time())):
        return None
    return credit


def charge_ref(charge):
    return hashlib.sha256(charge.encode()).hexdigest()


class Payments:
    def __init__(self, store, bot_id):
        self.wallet = Wallet(store, bot_id)
        self.store, self.prefix = store, self.wallet.prefix

    def rate(self):
        settings, _ = self.store.read(self.prefix + 'settings.json')
        return (settings or {}).get('stars', DEFAULT_STARS)

    def set_rate(self, stars, previous=None):
        if type(stars) is not int or not 1 <= stars <= 10000:
            raise WalletError('1 dan 10 000 gacha butun Stars miqdorini kiriting.')
        def save(old):
            settings = old or {}
            current = settings.get('stars', DEFAULT_STARS)
            if previous is not None and current not in (previous,stars):
                raise Conflict('Stars narxi boshqa oynada yangilangan.')
            return dict(settings, stars=stars)
        return change(self.store, self.prefix + 'settings.json',save)['stars']

    def receipt_path(self, rid):
        if not isinstance(rid, str) or not RECEIPT_ID.fullmatch(rid):
            raise WalletError('Chek topilmadi.')
        return self.prefix + 'receipts/' + rid + '.json'

    def get(self, rid):
        value, _ = self.store.read(self.receipt_path(rid))
        if not value:
            raise WalletError('Chek topilmadi.')
        return value

    def index(self, receipt):
        rid = receipt['id']
        summary = {k:receipt[k] for k in ('id','uid','stars','charge','state','at','revision')}
        summary['credit'] = receipt.get('credit',PRICE)
        summary['method'] = receipt.get('method','stars')
        def write(old):
            rows = dict(old or {})
            if rows.get(rid, {}).get('revision', 0) > summary['revision']:
                return rows
            rows[rid] = summary
            finals = sorted((r for r in rows.values() if r['state'] in FINAL),
                            key=lambda r:r['at'], reverse=True)
            for row in finals[50:]:
                del rows[row['id']]
            return rows
        change(self.store, self.prefix + 'review.json', write)

    def dashboard(self):
        entries, _ = self.store.read(self.prefix + 'review.json')
        rows = list((entries or {}).values())
        rows.sort(key=lambda r:r['at'], reverse=True)
        return {'stars':self.rate(), 'price':PRICE, 'receipts':rows}

    def received(self, uid, payment, secret):
        charge = payment.get('telegram_payment_charge_id')
        if not isinstance(charge, str) or not 1 <= len(charge) <= 512:
            raise WalletError('Telegram chek raqamini bermadi.')
        rid = charge_ref(charge)
        amount = payment.get('total_amount')
        credit = invoice_credit(payment.get('invoice_payload'), uid, amount, payment.get('currency'), secret,
                        check_expiry=False)
        if payment.get('currency') != 'XTR' or type(amount) is not int or amount <= 0:
            raise WalletError('Telegram Stars cheki kutilgan edi.')
        self.wallet.join(uid)
        entry = dict(id=rid, uid=uid, charge=charge, stars=amount, credit=credit or 0, state='pending' if credit else 'unmatched',
                     revision=1, at=now())
        receipt = change(self.store, self.receipt_path(rid), lambda old: old or entry)
        if (receipt['uid'], receipt['stars'], receipt['charge']) != (uid, amount, charge):
            raise WalletError('Chek ma’lumotlari avvalgi yozuvga mos kelmadi.')
        return self.remember(receipt)

    def test_card_receipt(self, uid, amount, card, proof):
        rid = charge_ref('test-card/' + proof['unique'])
        entry = dict(id=rid, uid=uid, method='card_test', charge=rid[:12], stars=0, credit=amount,
                     card=card, proof=proof, state='pending', revision=1, at=now())
        receipt = change(self.store,self.receipt_path(rid),lambda old: old or entry)
        if (receipt['uid'],receipt['credit'],receipt.get('card')) != (uid,amount,card):
            raise WalletError('Ushbu chek avval boshqa to‘ldirish uchun yuborilgan.')
        return self.remember(receipt)

    def remember(self, receipt):
        rid, uid = receipt['id'], receipt['uid']
        self.index(receipt)
        def remember(account):
            previous = account.get('receipts', [])
            if rid in previous: return account
            return dict(account, receipts=[rid, *previous][:12])
        change(self.store, self.wallet.path(uid), remember)
        return receipt

    def transition(self, rid, old_states, target, *, completed=None):
        def advance(row):
            if not row:
                raise WalletError('Chek topilmadi.')
            if row['state'] in (target, completed):
                return row
            if row['state'] not in old_states:
                raise WalletError('Chek holati o‘zgargan. Ro‘yxatni yangilang.')
            return dict(row, state=target, revision=row['revision'] + 1, changed=now())
        receipt = change(self.store, self.receipt_path(rid), advance)
        self.index(receipt)
        return receipt

    def decide(self, rid, decision, api):
        if decision == 'approve':
            receipt = self.transition(rid, {'pending'}, 'approving', completed='approved')
            if receipt['state'] == 'approving':
                self.wallet.deposit(receipt['uid'], rid, receipt.get('credit',PRICE))
                receipt = self.transition(rid, {'approving'}, 'approved')
        elif decision == 'refund' and self.get(rid).get('method') == 'card_test':
            receipt = self.transition(rid, {'pending'}, 'rejected')
        elif decision == 'refund':
            receipt = self.transition(rid, {'pending','unmatched'}, 'refunding', completed='refunded')
            if receipt['state'] == 'refunding':
                attempt = secrets.token_hex(8)
                def claim(row):
                    if row['state'] != 'refunding' or row.get('refund_until',0) > time.time():
                        return row
                    return dict(row, refund_attempt=attempt, refund_until=time.time()+25)
                receipt = change(self.store,self.receipt_path(rid),claim)
                if receipt.get('refund_attempt') != attempt or receipt['state'] != 'refunding':
                    return receipt
                try:
                    api.call('refundStarPayment', {'user_id':receipt['uid'], 'telegram_payment_charge_id':receipt['charge']})
                except Exception as err:
                    if not getattr(err, 'already_refunded', False):
                        change(self.store,self.receipt_path(rid),lambda row:
                               dict(row,refund_until=0) if row.get('refund_attempt')==attempt else row)
                        raise
                receipt = self.refunded(receipt['uid'], receipt['charge'])
        else:
            raise WalletError('Qarorni tanlang.')
        self.index(receipt)
        self.notify(receipt, api)
        return receipt

    def refunded(self, uid, charge):
        rid = charge_ref(charge)
        row = self.get(rid)
        if row['uid'] != uid:
            raise WalletError('To‘lov egasi mos kelmadi.')
        if row['state'] != 'refunded':
            self.transition(rid, {'pending','unmatched','approved','approving'}, 'refunding', completed='refunded')
            self.wallet.reverse_deposit(uid, rid)
            row = self.transition(rid, {'refunding'}, 'refunded')
        self.index(row)
        return row

    def notify(self, receipt, api):
        state = receipt['state']
        uid = receipt['uid']
        credit = receipt.get('credit',PRICE)
        messages = {
            'pending':f'🧾 {receipt["stars"]} ⭐ uchun Telegram cheki qabul qilindi. Admin tasdiqlagach balansingizga {som(credit)} qo‘shiladi. Holatni /balans orqali ko‘ring.',
            'unmatched':'🧾 To‘lov cheki qo‘shimcha tekshiruvga yuborildi. Murojaat uchun /paysupport.',
            'approved':f'✅ Chekingiz tasdiqlandi. Balansingizga {som(credit)} qo‘shildi. Sertifikatni ochish uchun /yangi ni bosing.',
            'refunded':f'↩️ {receipt["stars"]} ⭐ Telegram hisobingizga qaytarildi. Tafsilotlar uchun /balans.',
        }
        if receipt.get('method') == 'card_test':
            messages.update(pending=f'🧾 {som(credit)} sinov cheki adminga topshirildi.',
                            rejected='Sinov cheki rad etildi. Holatni /balans orqali ko‘rasiz.')
        if state not in messages:
            return
        path = self.receipt_path(receipt['id'])
        row, tag = self.store.read(path)
        if row['state'] != state or row.get('notified') == state or (row.get('delivery_state') == state and row.get('delivery_until', 0) > time.time()):
            return
        try:
            owned = self.store.put(path, dict(row, delivery_state=state, delivery_until=time.time()+25), tag)
        except Conflict:
            return
        try:
            api.message(uid, messages[state])
        except Exception:
            # The receipt and ledger already committed. Admin may retry delivery.
            try:
                self.store.put(path, dict(row, delivery_until=0), owned)
            except Conflict:
                pass
            return
        try:
            self.store.put(path, dict(row, notified=state, delivery_until=0), owned)
        except Conflict:
            pass

    def support(self, uid, text):
        if not 5 <= len(text) <= 1000:
            raise WalletError('Savolni 5–1000 ta belgi bilan yozing.')
        path = self.prefix + 'support.json'
        def submit(old):
            rows = dict(old or {})
            previous = rows.get(str(uid), {})
            if previous.get('status') == 'pending' and previous.get('question') == text:
                return rows
            rows[str(uid)] = dict(uid=uid, question=text, at=now(), status='pending')
            return rows
        change(self.store, path, submit)

    def tickets(self):
        rows = self.store.read(self.prefix + 'support.json')[0] or {}
        return sorted(rows.values(), key=lambda r:r['at'], reverse=True)

    def reply(self, uid, ticket_at, text, api):
        if not isinstance(text,str) or not 1 <= len(text.strip()) <= 1000:
            raise WalletError('Javobni 1–1000 ta belgi bilan yozing.')
        path = self.prefix + 'support.json'
        def claim(old):
            rows = dict(old or {})
            ticket = rows.get(str(uid))
            if not ticket or ticket['at'] != ticket_at:
                raise WalletError('Murojaat yangilangan. Ro‘yxatni yangilang.')
            if ticket['status'] == 'answered':
                return rows
            if ticket.get('until',0) > time.time():
                raise WalletError('Javob yuborilmoqda. Biroz kuting.')
            rows[str(uid)] = dict(ticket, status='sending', until=time.time()+25)
            return rows
        rows = change(self.store,path,claim)
        ticket = rows[str(uid)]
        if ticket['status'] != 'answered':
            api.message(uid, '💬 Admin javobi\n\n' + text.strip())
            def finish(old):
                current = old.get(str(uid))
                if current != ticket:
                    return old
                return {**old, str(uid):dict(ticket, status='answered', answer=text.strip(), until=0)}
            change(self.store,path,finish)


def pre_checkout(query, api):
    buyer = (query.get('from') or {}).get('id')
    credit = invoice_credit(query.get('invoice_payload'), buyer, query.get('total_amount'), query.get('currency'),
                 api.invoice_key, check_expiry=True)
    params = {'pre_checkout_query_id':query['id'], 'ok':credit is not None}
    if credit is None:
        params['error_message'] = 'Hisob eskirgan yoki sizga tegishli emas. Botda /tolov orqali yangisini oling.'
    try:
        api.call('answerPreCheckoutQuery', params)
    except Exception as err:
        if getattr(err,'code',None) != 400:
            raise


def financial_update(update, api, payments):
    """Receipts do not share a menu cursor; a delayed paid update is always booked."""
    if update.get('callback_query'):
        from chat_admin import callback
        callback(update['callback_query'],api,payments)
        return True
    query = update.get('pre_checkout_query')
    if query:
        pre_checkout(query, api)
        return True
    msg = update.get('message') or {}
    payment = msg.get('successful_payment')
    refund = msg.get('refunded_payment')
    if not payment and not refund:
        return False
    chat = msg.get('chat') or {}
    uid = chat.get('id')
    if chat.get('type') != 'private' or type(uid) is not int or uid <= 0:
        return True
    if any(msg.get(field) for field in ('forward_origin','forward_from','forward_sender_name','is_automatic_forward')):
        return True
    if payment and (msg.get('from') or {}).get('id',uid) != uid:
        return True
    try:
        row = payments.received(uid, refund or payment, api.invoice_key)
        if refund:
            row = payments.refunded(uid, row['charge'])
        payments.notify(row, api)
        if not refund:
            from chat_admin import alert
            alert(payments,row,api)
    except WalletError as exc:
        # Malformed/inapplicable service messages must not stall all following updates.
        print('Payment update:', type(exc).__name__, flush=True)
    return True
