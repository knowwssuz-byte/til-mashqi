import tempfile
import unittest
from unittest.mock import Mock, patch

from accounts import ADMIN, AccountError, Accounts, Identity
from api.account import handler
from certificate_http import LocalArchive
from wallet import Wallets


class TelegramAdminCreditTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = LocalArchive(directory.name)
        self.accounts = Accounts(store)
        self.identity = self.accounts.telegram_identity(123456789, '')
        self.wallets = Wallets(store)
        self.body = dict(telegramId='123456789', stars=25, note='Test credit',
                         id='12345678-1111-2222-3333-123456789abc')

    def test_credit_and_retry(self):
        for _ in range(2):
            result = self.wallets.telegram_credit(self.accounts, self.body)
            self.assertEqual(result, dict(login=self.identity.login, balance=2500))
        state = self.wallets.read()
        wallet = state['wallets'][self.identity.login]
        self.assertEqual(wallet.get('bonus', 0), 0)
        activities = self.wallets.details(self.identity)['activity']
        self.assertEqual([(x['kind'], x['amount']) for x in activities], [('admin-tg-credit', 2500)])
        with self.assertRaises(AccountError) as raised:
            self.wallets.telegram_credit(self.accounts, dict(self.body, stars=26))
        self.assertEqual(raised.exception.status, 409)

    def test_invalid_and_unknown(self):
        for key, value, status in [('telegramId', 'tg:123', 400), ('telegramId', '555', 404),
                                   ('stars', True, 400), ('stars', 0, 400), ('stars', 1001, 400)]:
            with self.subTest(key=key, value=value), self.assertRaises(AccountError) as raised:
                self.wallets.telegram_credit(self.accounts, dict(self.body, **{key: value}))
            self.assertEqual(raised.exception.status, status)
        self.assertEqual(self.wallets.read()['wallets'], {})

    @patch('api.account.same_origin', return_value=True)
    def test_route_checks_admin_and_dispatches(self, _):
        request = Mock()
        request.json_body.return_value = self.body
        with patch.object(self.accounts, 'current', return_value=self.identity):
            with self.assertRaises(AccountError) as raised:
                handler.handle_post(request, 'telegram-credit', self.accounts, self.wallets)
        self.assertEqual(raised.exception.status, 403)
        self.assertEqual(self.wallets.read()['wallets'], {})
        with patch.object(self.accounts, 'current', return_value=Identity(ADMIN, 'test')):
            handler.handle_post(request, 'telegram-credit', self.accounts, self.wallets)
        request.respond.assert_called_once_with(200, dict(login=self.identity.login, balance=2500))
