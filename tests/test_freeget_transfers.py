"""Regression checks run against the local, transactional catalog only."""
import base64
import io
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

from PIL import Image
from accounts import AccountError, Identity, Accounts
from certificate_http import LocalArchive
from receipts import save_receipt
from wallet import Wallets, card_ready
from stars import Stars


class TransferTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = LocalArchive(directory.name)
        self.wallet = Wallets(self.store)
        self.user = Identity('customer', 'test')
        self.params = dict(price=100, ieltsPrice=200, card='0000000000001234', recipient='Test User',
                           starDisplayRate=10, telegramPaymentSupport='@test_user', cardEnabled=True)
        self.wallet.set_settings(self.params)
        self.body = dict(id=str(uuid.uuid4()), amount=25000, card=self.params['card'], reference='AB-1234')

    def submit(self, body=None, receipt='local-testone', login='customer'):
        return self.wallet.request_topup(login, body or self.body, receipt, 'sponsor')

    def decide(self, decision='approved'):
        return self.wallet.decide_topup(dict(id=self.body['id'], decision=decision))

    def test_concurrent_submit_and_approval(self):
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: self.submit(), range(6)))
            self.assertEqual(len({item['id'] for item in results}), 1)
            self.assertEqual(self.wallet.topups()['pending'], 1)
            self.assertEqual(self.wallet.header(self.user)['balance'], 0)
            list(pool.map(lambda _: self.decide(), range(6)))
        self.assertEqual(self.wallet.header(self.user)['balance'], 25000)
        self.assertEqual(self.wallet.read()['wallets']['sponsor']['bonus'], 7500)
        with self.assertRaises(AccountError):
            self.decide('rejected')

    def test_reject_and_resubmit(self):
        self.submit()
        self.decide('rejected')
        with self.assertRaises(AccountError):
            self.decide()
        self.assertEqual(self.wallet.header(self.user)['balance'], 0)
        self.submit(dict(self.body, id=str(uuid.uuid4())))
        self.assertEqual(self.wallet.topups()['pending'], 1)

    def test_duplicate_reference_or_image(self):
        self.submit()
        for _ in range(2):
            other = dict(self.body, id=str(uuid.uuid4()), reference='aB- 1234')
            with self.assertRaises(AccountError):
                self.submit(other, 'local-testtwo', 'other')
            with self.assertRaises(AccountError):
                self.submit(dict(other, reference='other123'), 'alternate-testone', 'other')
            self.decide()

    def test_invalid_and_changed_details(self):
        for invalid in [{'amount': True}, {'amount': -2}, {'amount': 1.5}, {'amount': 0}, {'id': 'bad'},
                        {'reference': ' a  '}, {'card': '0000000000004321'}, {'login':'other'}]:
            with self.assertRaises(AccountError):
                self.submit(dict(self.body, **invalid))
        with self.assertRaises(AccountError):
            self.submit(receipt=None)
        self.wallet.set_settings(dict(self.params, cardEnabled=False))
        self.assertFalse(self.wallet.details(self.user)['card'])
        with self.assertRaises(AccountError):
            self.submit()

    def test_stale_settings(self):
        settings = self.wallet.settings()
        self.assertTrue(card_ready(settings))
        self.wallet.set_settings(dict(settings, price=1400))
        with self.assertRaises(AccountError):
            self.wallet.set_settings(settings)
        self.assertEqual(self.wallet.settings()['effectiveCefrStars'], 140)
        with self.assertRaises(AccountError):
            self.wallet.set_settings(dict(self.params, card='123'))
        self.assertEqual(self.wallet.settings()['price'], 1400)

    def test_telegram_separate_currency(self):
        tg = Identity('tg:123', 'test')
        self.assertEqual(self.wallet.details(tg)['card'], '')
        with self.assertRaises(AccountError):
            self.submit(login=tg.login)

    def test_receipt_image(self):
        raw = io.BytesIO()
        Image.new('RGB', (100,120), 'white').save(raw, 'PNG')
        key = save_receipt(self.store, self.user.login, self.body['id'], base64.b64encode(raw.getvalue()).decode())
        self.submit(receipt=key)
        self.assertEqual(self.wallet.topup_receipt(self.body['id']), key)
        self.assertEqual(self.store.read_bytes(key)[0][:2], b'\xff\xd8')
        with self.assertRaises(AccountError):
            save_receipt(self.store, self.user.login, self.body['id'], 'QUJD')

    def test_bonus_and_manual_credit(self):
        self.submit()
        self.decide()
        bonus = Stars(self.wallet)
        key = str(uuid.uuid4())
        bonus.request_payout('sponsor', dict(id=key, units=1000, card=self.params['card']))
        for _ in range(2):
            bonus.decide(dict(id=key, decision='rejected'))
        self.assertEqual(self.wallet.read()['wallets']['sponsor']['bonus'], 7500)
        auth = Accounts(self.store)
        auth.register('sponsor', b'local-fixture-1234')
        credit = dict(id=str(uuid.uuid4()), login='sponsor', amount=3000)
        for _ in range(2):
            self.assertEqual(self.wallet.credit(auth, credit)['balance'], 10500)
