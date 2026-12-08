"""Service balances and access to purchased examples in the existing private store."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone

from cert_config import KEY_PATTERN
from cloud_store import Conflict, StorageError
from statistics_cefr import record_export

PRICE = 30_000
REWARD = 10_000


class WalletError(ValueError):
    """A recoverable problem which can be shown to a customer."""


def som(value):
    return f'{value:,}'.replace(',', ' ') + ' so‘m'


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def change(store, path, update):
    """A conditional write. Callbacks change only this record and may be replayed."""
    for attempt in range(7):
        old, etag = store.read(path)
        new = update(old)
        if new == old:
            return old
        try:
            store.put(path, new, etag)
            return new
        except Conflict:
            time.sleep(.015 * (attempt + 1))
    raise Conflict('Bir vaqtda boshqa amal bajarilmoqda. Qayta urinib ko‘ring.')


class Wallet:
    def __init__(self, store, bot_id):
        if not re.fullmatch(r'[0-9]{1,20}', str(bot_id)):
            raise ValueError('Invalid bot identity.')
        self.store = store
        self.prefix = f'bot-{bot_id}/commerce/v1/'

    def path(self, uid):
        if type(uid) is not int or not 0 < uid < 2**53:
            raise WalletError('Hisob topilmadi.')
        return f'{self.prefix}accounts/{uid}.json'

    def join(self, uid, inviter=None):
        path = self.path(uid)
        current, _ = self.store.read(path)
        if current is not None:
            return current
        if inviter == uid or not (type(inviter) is int and 0 < inviter < 2**53):
            inviter = None
        if inviter and self.store.read(self.path(inviter))[0] is None:
            inviter = None
        account = dict(balance=0, inviter=inviter, bonus_due=False, rewarded=False,
                       deposits=0, entries={}, reward_wanted=False, reward_version=0, joined=now())
        try:
            self.store.put(path, account)
            return account
        except Conflict:
            return self.account(uid)

    def account(self, uid):
        account, _ = self.store.read(self.path(uid))
        if account is None:
            raise WalletError('Avval shaxsiy hisobingizga kiring.')
        return account

    @staticmethod
    def qualify(account):
        if not account['inviter']:
            return account
        wants = account['deposits'] >= PRICE or any(
            item.get('ready') for item in account['entries'].values() if item['kind'] == 'pdf')
        if wants == account.get('reward_wanted',False):
            return account
        return dict(account, reward_wanted=wants, bonus_due=True,
                    reward_version=account.get('reward_version',0) + 1)

    def _reward(self, uid, account):
        if not account['bonus_due'] or not account['inviter']:
            return account
        ref = f'bonus:{uid}'
        version = account['reward_version']
        amount = REWARD if account['reward_wanted'] else 0
        def credit(parent):
            if not parent:
                raise StorageError('Referral account is missing.')
            previous = parent['entries'].get(ref,{})
            if previous.get('version',0) >= version:
                return parent
            entry = dict(kind='bonus', amount=amount, version=version, at=now())
            return dict(parent, balance=parent['balance'] + amount - previous.get('amount',0),
                        entries={**parent['entries'], ref:entry})
        change(self.store, self.path(account['inviter']), credit)
        def finish(current):
            if current['reward_version'] != version:
                return current
            return dict(current, rewarded=bool(amount), bonus_due=False)
        return change(self.store, self.path(uid), finish)

    def summary(self, uid):
        return self._reward(uid, self.account(uid))

    def manual_credit(self, uid, request_id, amount, reason):
        if not isinstance(request_id, str) or not re.fullmatch(r'[a-f0-9-]{36}', request_id):
            raise WalletError('Amal identifikatori noto‘g‘ri.')
        if type(amount) is not int or not 1 <= amount <= 10_000_000:
            raise WalletError('Summani 1 dan 10 000 000 so‘mgacha kiriting.')
        if not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 160:
            raise WalletError('Sababni 3–160 belgi bilan yozing.')
        reason = reason.strip()
        key = 'admin-credit:' + request_id

        def post(account):
            if account is None:
                raise WalletError('Hisob topilmadi. Foydalanuvchi avval botni ishga tushirsin.')
            entries = account['entries']
            previous = entries.get(key)
            if previous:
                if previous['amount'] != amount or previous['reason'] != reason:
                    raise WalletError('Bu amal boshqa summa yoki sabab bilan yozilgan.')
                return account
            entry = dict(kind='admin_credit', amount=amount, reason=reason, at=now())
            return dict(account, balance=account['balance'] + amount, entries={**entries, key:entry})

        account = change(self.store, self.path(uid), post)
        return account

    def deposit(self, uid, receipt, amount):
        if type(amount) is not int or amount <= 0:
            raise WalletError('To‘lov summasi noto‘g‘ri.')
        ref = 'deposit:' + receipt
        def post(account):
            if not account:
                raise WalletError('Hisob topilmadi.')
            if 'refund:' + receipt in account['entries']:
                return account
            existing = account['entries'].get(ref)
            if existing:
                if existing['amount'] != amount:
                    raise WalletError('To‘lov summasi avvalgi yozuvga mos kelmadi.')
                return account
            total = account['deposits'] + amount
            entry = dict(kind='deposit', amount=amount, at=now())
            return self.qualify(dict(account, balance=account['balance'] + amount, deposits=total,
                                     entries={**account['entries'], ref:entry}))
        return self._reward(uid, change(self.store, self.path(uid), post))

    def reverse_deposit(self, uid, receipt):
        # Store a tombstone even when refund and approval messages cross.
        ref = 'refund:' + receipt
        def reverse(account):
            if ref in account['entries']:
                return account
            amount = account['entries'].get('deposit:' + receipt, {}).get('amount', 0)
            entry = dict(kind='refund', amount=-amount, at=now())
            return self.qualify(dict(account, balance=account['balance'] - amount, deposits=account['deposits'] - amount,
                                     entries={**account['entries'], ref:entry}))
        return self._reward(uid,change(self.store, self.path(uid), reverse))

    def order(self, uid, key, render_pdf):
        if not KEY_PATTERN.fullmatch(key):
            raise WalletError('Buyurtma topilmadi.')
        reference = 'pdf:' + key
        account = self.account(uid)
        if reference in account['entries']:
            return self.finish(uid, key)
        if account['balance'] < PRICE:
            raise WalletError(f'Balansingiz {som(account["balance"])}. Bir PDF uchun {som(PRICE)} kerak.')
        # Stage the finished bytes privately before a debit. A retry can fulfill
        # the same entitlement even if the draft or the Telegram session changes.
        staged = self.prefix + 'prepared/' + key + '.pdf'
        content, _ = self.store.read_bytes(staged)
        if content is None:
            content = render_pdf()
            try:
                self.store.write_bytes(staged, content, 'application/pdf')
            except Conflict:
                content, _ = self.store.read_bytes(staged)
        if not content or not content.startswith(b'%PDF-'):
            raise StorageError('Prepared PDF is missing.')
        def debit(current):
            if reference in current['entries']:
                return current
            if current['balance'] < PRICE:
                raise WalletError('Balansingiz yetarli emas. Hisobni to‘ldirib, qayta urining.')
            entry = dict(kind='pdf', amount=-PRICE, at=now(), ready=False)
            return dict(current, balance=current['balance'] - PRICE, entries={**current['entries'], reference:entry})
        change(self.store, self.path(uid), debit)
        return self.finish(uid, key, content)

    def finish(self, uid, key, content=None):
        if not KEY_PATTERN.fullmatch(key):
            raise WalletError('Buyurtma topilmadi.')
        ref = 'pdf:' + key
        account = self.account(uid)
        entry = account['entries'].get(ref)
        if not entry:
            raise WalletError('Buyurtma topilmadi.')
        if entry['ready']:
            self._reward(uid, account)
            return
        if content is None:
            content, _ = self.store.read_bytes(self.prefix + 'prepared/' + key + '.pdf')
        if not content:
            raise StorageError('Purchased PDF temporarily unavailable.')
        self.store.publish_pdf(key, content)
        record_export(self.store, key)
        def complete(current):
            if current['entries'][ref]['ready']:
                return current
            entries = {**current['entries'], ref:dict(current['entries'][ref], ready=True)}
            return self.qualify(dict(current, entries=entries))
        self._reward(uid, change(self.store, self.path(uid), complete))
