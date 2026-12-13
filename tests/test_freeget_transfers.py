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

    def test_registration_password_length(self):
        from accounts import password_bytes
        with self.assertRaises(AccountError):
            password_bytes('abc12', new=True)
        self.assertEqual(password_bytes('abc123', new=True), b'abc123')
        self.assertEqual(password_bytes('123456', new=True), b'123456')
        self.assertEqual(password_bytes('existing-password-123', new=True), b'existing-password-123')

    def test_no_bank_reference(self):
        self.body.pop('reference')
        record = self.submit()
        self.assertTrue(record['automatic'])
        self.assertEqual(record, self.submit())
        with self.assertRaises(AccountError):
            self.submit(dict(self.body, id=str(uuid.uuid4())))
        self.decide()
        with self.assertRaises(AccountError):
            self.submit(dict(self.body, id=str(uuid.uuid4())), login='other')
        self.assertEqual(self.wallet.header(self.user)['balance'], 25000)

    def test_referral_metrics_and_payout(self):
        sponsor = Identity('sponsor', 'test')
        self.body.pop('reference')
        self.submit()
        self.decide()
        self.body['id'] = str(uuid.uuid4())
        self.submit(receipt='local-testtwo')
        self.decide()
        result = self.wallet.details(sponsor, referral=True)
        self.assertEqual((result['payers'], result['count'], result['earned']), (1, 2, 15000))
        self.assertNotIn('customer', str(result))
        req = dict(id=str(uuid.uuid4()), units=5000, card=self.params['card'])
        service = Stars(self.wallet)
        service.request_payout('sponsor', req)
        with self.assertRaises(AccountError):
            service.request_payout('sponsor', dict(req, id=str(uuid.uuid4())))
        pending = self.wallet.details(sponsor, referral=True)
        self.assertEqual((pending['available'], pending['pending']), (10000, 5000))
        self.assertNotIn(req['card'], str(pending))
        service.decide(dict(id=req['id'], decision='paid'))
        paid = self.wallet.details(sponsor, referral=True)
        self.assertEqual((paid['available'], paid['pending'], paid['paid']), (10000, 0, 5000))

    def test_telegram_refunds_dont_inflate_summary(self):
        service = Stars(self.wallet)
        account = Identity('tg:77', 'test')
        service.credit('tg:88', account.login, 'sample', 'fixture', 50)
        service.credit('tg:88', account.login, 'sample', 'fixture', 50)
        self.assertEqual(self.wallet.details(account, referral=True)['earned'], 1500)
        service.refund('sample')
        summary = self.wallet.details(account, referral=True)
        self.assertEqual((summary['available'], summary['earned'], summary['payers']), (0, 0, 0))
        self.assertEqual(summary['history'][0]['status'], 'cancelled')

    def test_rate_change_after_confirmation(self):
        service = Stars(self.wallet)
        account = Identity('tg:77', 'test')
        service.credit('tg:88', account.login, 'sample', 'fixture', 50)
        self.wallet.set_settings(dict(self.params, starPayoutRate=0))
        req = dict(id=str(uuid.uuid4()), units=150, card=self.params['card'], rate=100)
        with self.assertRaises(AccountError):
            service.request_payout(account.login, req)
        self.wallet.set_settings(dict(self.params, starPayoutRate=200))
        with self.assertRaises(AccountError):
            service.request_payout(account.login, req)
        service.request_payout(account.login, dict(req, rate=200))
        self.wallet.set_settings(dict(self.params, starPayoutRate=300))
        summary = self.wallet.details(account, referral=True)
        self.assertEqual((summary['pending'], summary['rate']), (300, 300))

    def test_rate_range_conflict_and_other_settings(self):
        self.assertEqual(self.wallet.settings()['referralPercent'], 30)
        for value in (-1, 101, 5.1, True, '40', None):
            with self.assertRaises(AccountError):
                self.wallet.set_referral_percent(dict(percent=value, previous=30))
        before = self.wallet.settings()['revision']
        changed = self.wallet.set_referral_percent(dict(percent=17, previous=30))
        self.assertEqual(changed['previousRevision'], before)
        with self.assertRaises(AccountError):
            self.wallet.set_referral_percent(dict(percent=11, previous=30))
        self.wallet.set_settings(dict(self.params, revision=changed['revision'], price=1200))
        self.assertEqual(self.wallet.header(self.user)['referralPercent'], 17)

    def test_card_bonus_rate_at_approval_and_history(self):
        self.submit()
        self.wallet.set_referral_percent(dict(percent=17, previous=30))
        self.decide()
        self.wallet.set_referral_percent(dict(percent=100, previous=17))
        self.decide()
        self.assertEqual(self.wallet.read()['wallets']['sponsor']['bonus'], 4250)
        summary = self.wallet.details(Identity('sponsor', 'test'), referral=True)
        self.assertEqual(summary['referralPercent'], 100)
        self.assertEqual(summary['history'][0]['percent'], 17)

    def test_no_bonus_still_credits_customer(self):
        self.wallet.set_referral_percent(dict(percent=0, previous=30))
        self.submit()
        self.decide()
        self.assertEqual(self.wallet.header(self.user)['balance'], 25000)
        self.assertNotIn('sponsor', self.wallet.read()['wallets'])

    def test_stars_refunds_keep_original_rate(self):
        service = Stars(self.wallet)
        def charge(key):
            service.credit('tg:88', 'tg:99', key, 'fixture', 20)
        self.wallet.set_referral_percent(dict(percent=17, previous=30))
        charge('first')
        self.wallet.set_referral_percent(dict(percent=0, previous=17))
        charge('paused')
        self.wallet.set_referral_percent(dict(percent=100, previous=0))
        charge('full')
        self.assertEqual(self.wallet.read()['wallets']['tg:99']['bonus'], 2340)
        for key in ['first', 'paused', 'first']:
            service.refund(key)
        self.assertEqual(self.wallet.read()['wallets']['tg:99']['bonus'], 2000)

    def test_directory_excludes_secrets_and_admin(self):
        from accounts import user_path
        from presence import statuses
        for key in ['admin', 'customer', 'tg:999', 'tg%3A888', 'other/path']:
            self.store.put(user_path(key), {'password': 'never_return_this'})
        result = statuses(self.store, directory=True)
        self.assertEqual(result['users'], ['customer', 'tg:888', 'tg:999'])
        self.assertNotIn('never_return_this', str(result))

    def test_presence_multitab_old_updates_and_expiry(self):
        from unittest.mock import patch
        from presence import heartbeat, statuses
        def send(tab, sequence, visible):
            heartbeat(self.store, self.user, dict(login='customer', tab=tab*32,
                      sequence=sequence, visible=visible))
        def online():
            return statuses(self.store)['activity'][0]['online']
        with patch('presence.time.time', return_value=1000) as clock:
            send('a', 1, True)
            send('b', 1, True)
            send('a', 3, False)
            self.assertTrue(online())
            send('b', 2, False)
            send('a', 2, True)
            self.assertFalse(online())
            send('a', 4, True)
            clock.return_value = 1059
            self.assertTrue(online())
            clock.return_value = 1060
            self.assertFalse(online())
            clock.return_value = 1200
            self.assertEqual(statuses(self.store)['activity'], [])
            self.assertEqual(statuses(self.store, directory=True)['activity'][0]['seen'], 1000)

    def test_presence_identity_and_payload(self):
        from presence import heartbeat
        data = dict(login=self.user.login, tab='a'*32, sequence=1, visible=True)
        for override in [dict(login='someone'), dict(tab=''), dict(sequence=-5), dict(visible='false')]:
            with self.assertRaises(AccountError):
                heartbeat(self.store, self.user, dict(data, **override))
