import tempfile
import unittest
from unittest.mock import patch
from api.telegram import handle_update
from certificate_http import LocalArchive
from stars import invoice_status
from wallet import Wallets


class BotTests(unittest.TestCase):
    @patch('wallet.payment_token_ready', return_value=True)
    @patch('api.telegram.bot_api')
    def test_payment(self, bot, ready):
        with tempfile.TemporaryDirectory() as directory, patch('api.telegram.PrivateStore', return_value=LocalArchive(directory)) as store:
            wallets = Wallets(store())
            wallets.set_settings(dict(price=100, ieltsPrice=200, starDisplayRate=10,
                                      telegramPaymentSupport='@test_user', cardEnabled=False))
            sender = {'id': 123}
            def command(text):
                handle_update({'message': {'chat': {'type': 'private', 'id': 123}, 'from': sender, 'text': text}})
                return bot.call_args.args
            for cmd in ['/start stars', '/stars']:
                link = command(cmd)[1]['reply_markup']['inline_keyboard'][-1][0]['web_app']['url']
                self.assertTrue(link.endswith('/?view=topup-stars'))
            method, invoice = command('/stars 50')
            self.assertEqual(method, 'sendInvoice')
            self.assertEqual(invoice['currency'], 'XTR')
            self.assertEqual(invoice['prices'][0]['amount'], 50)
            receipt = dict(invoice_payload=invoice['payload'], currency='XTR', total_amount=50)
            ref = invoice['payload'].split(':')[-1]
            for payer in (456, 123):
                handle_update({'pre_checkout_query': {**receipt, 'from': {'id': payer}, 'id': 'test'}})
                self.assertEqual(bot.call_args.args[1]['ok'], payer == 123)
            self.assertEqual(invoice_status(wallets.read(), 'tg:123', ref), 'pending')
            receipt['telegram_payment_charge_id'] = 'test-charge'
            for _ in range(2):
                handle_update({'message': {'from': sender, 'successful_payment': receipt}})
            self.assertEqual(len(wallets.read()['starPayments']), 1)
            self.assertEqual(invoice_status(wallets.read(), 'tg:123', ref), 'paid')
            handle_update({'message': {'refunded_payment': receipt}})
            self.assertEqual(invoice_status(wallets.read(), 'tg:123', ref), 'refunded')
