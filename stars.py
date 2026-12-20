"""Atomic Telegram Stars deposits, referral rewards and manual payout requests."""
import re
import secrets
from accounts import AccountError
from wallet import add_funds, empty_wallet, now, payout_rate, referral_percent, validate_id


def invoice_request(settings, login, units):
    if settings['starPaymentStatus'] != 'ready':
        raise AccountError(409, 'Stars orqali to‘ldirish hozircha ochilmagan.')
    if type(units) is not int or not 1 <= units <= 1000:
        raise AccountError(400, '1 dan 1000 gacha butun Stars kiriting.')
    reference = secrets.token_hex(12)
    return {
        'title': 'Sertifikatchi balansi',
        'description': f'Sertifikatchi hisobiga {units} Stars qo‘shish',
        'payload': f'topup:{login[3:]}:{units}:{reference}',
        'currency': 'XTR', 'provider_token': '',
        'prices': [{'label': 'Sertifikatchi balansi', 'amount': units}],
    }, reference


def invoice_fields(payer, payload, currency, stars):
    match = re.fullmatch(r'topup:([1-9][0-9]{0,15}):([1-9][0-9]{0,3}):[a-f0-9]{24}', payload)
    if not match or int(match[1]) != payer or int(match[2]) != stars or currency != 'XTR':
        raise AccountError(400, 'To‘lov ma’lumotlari mos kelmadi.')
    return f'tg:{payer}'


def invoice_status(state, login, reference):
    if not isinstance(reference, str) or not re.fullmatch(r'[a-f0-9]{24}', reference):
        raise AccountError(400, 'To‘lov raqami noto‘g‘ri.')
    receipts = [record for record in state.get('starPayments', {}).values()
                if record['login'] == login and record['payload'].endswith(':' + reference)]
    if any(not record['refunded'] for record in receipts):
        return 'paid'
    return 'refunded' if receipts else 'pending'


class Stars:
    def __init__(self, wallets):
        self.wallets = wallets

    def credit(self, login, referrer, charge_id, payload, stars):
        def credit_once(state):
            payments = state.setdefault('starPayments', {})
            if charge_id in payments:
                return False, None
            # Each Stars unit has 100 internal units. Telegram charge IDs are unique.
            wallet = state['wallets'].setdefault(login, empty_wallet())
            add_funds(wallet, stars * 100)
            wallet['credits'][charge_id] = {'amount': stars * 100, 'kind': 'star-topup', 'at': now()}
            percent = referral_percent(state['settings'])
            bonus = stars * percent if referrer and referrer != login else 0
            if bonus:
                other = state['wallets'].setdefault(referrer, empty_wallet())
                other['bonus'] = other.get('bonus', 0) + bonus
                other['credits'][charge_id] = {'amount': bonus, 'kind': 'referral', 'at': now(), 'percent': percent}
            payments[charge_id] = {'login': login, 'referrer': referrer, 'payload': payload,
                                   'stars': stars, 'refunded': False, 'referralBonus': bonus, 'referralPercent': percent}
            return True, None
        return self.wallets.update(credit_once)

    def refund(self, charge_id):
        def reverse(state):
            record = state.get('starPayments', {}).get(charge_id)
            if not record or record['refunded']:
                return False, None
            wallet = state['wallets'][record['login']]
            wallet['balance'] -= record['stars'] * 100
            # Older payments predate configurable rates. Reverse the original award only.
            if record['referrer'] and record['referrer'] != record['login'] and record.get('referralBonus', 1):
                other = state['wallets'][record['referrer']]
                old_credit = other['credits'].get(charge_id, {})
                bonus = record.get('referralBonus', old_credit.get('amount', record['stars'] * 30))
                other['bonus'] -= bonus
                if other['bonus'] < 0 or other['balance'] + other['bonus'] < 0:
                    pending = (entry for entry in state.get('withdrawals', {}).values()
                               if entry['login'] == record['referrer'] and entry['status'] == 'pending')
                    for entry in pending:
                        other['bonus'] += entry['amount']
                        entry.update(status='rejected', decidedAt=now())
            record['refunded'] = True
            return True, None
        return self.wallets.update(reverse)

    def request_payout(self, login, body):
        request_id = validate_id(body.get('id'))
        units = body.get('units')
        card = body.get('card')
        telegram = login.startswith("tg:")
        if body.get('login', login) != login:
            raise AccountError(409, 'Hisob o‘zgardi. Ma’lumotlarni yangilang.')
        if type(units) is not int or not 1 <= units <= 100_000_000 or (telegram and units < 100):
            raise AccountError(400, 'Kamida 1 ⭐ kiriting.' if telegram else 'Kamida 1 so‘m kiriting.')
        if not isinstance(card, str) or not re.fullmatch(r'[0-9]{16}', card):
            raise AccountError(400, '16 xonali karta raqamini kiriting.')

        def reserve(state):
            requests = state.setdefault('withdrawals', {})
            previous = requests.get(request_id)
            if previous:
                if (previous['login'], previous['amount'], previous['card']) != (login, units, card):
                    raise AccountError(409, 'So‘rov ma’lumotlari o‘zgargan.')
                return False, previous['status']
            rate = payout_rate(state['settings']) if telegram else 100
            if not rate:
                raise AccountError(409, 'Yechish kursi hali sozlanmagan.')
            if telegram and body.get('rate') != rate:
                raise AccountError(409, 'Kurs o‘zgardi. Yangi summani tekshiring.')
            wallet = state['wallets'].setdefault(login, empty_wallet())
            if min(wallet.get('bonus', 0), wallet['balance'] + wallet.get('bonus', 0)) < units:
                raise AccountError(402, 'Yechish uchun referal bonusi yetarli emas.')
            if any(item['login'] == login and item['status'] == 'pending'
                   and item['amount'] == units and item['card'] == card for item in requests.values()):
                raise AccountError(409, 'Shu kartaga ayni summa uchun so‘rov tekshiruvda.')
            wallet['bonus'] -= units
            requests[request_id] = {'login': login, 'amount': units, 'payout': units * rate // 100,
                                    'card': card, 'status': 'pending', 'at': now()}
            return True, 'pending'
        return self.wallets.update(reserve)

    def payouts(self):
        requests = self.wallets.read().get('withdrawals', {})
        return [dict(request, id=key) for key, request in requests.items() if request['status'] == 'pending']

    def decide(self, body):
        request_id = validate_id(body.get('id'))
        decision = body.get('decision')
        if decision not in ('paid', 'rejected'):
            raise AccountError(400, 'So‘rov holatini tanlang.')

        def decide_once(state):
            request = state.get('withdrawals', {}).get(request_id)
            if not request:
                raise AccountError(404, 'So‘rov topilmadi.')
            if request['status'] == decision:
                return False, decision
            if request['status'] != 'pending':
                raise AccountError(409, 'So‘rov yakunlangan.')
            if decision == 'rejected':
                wallet = state['wallets'][request['login']]
                wallet['bonus'] = wallet.get('bonus', 0) + request['amount']
            request.update(status=decision, decidedAt=now())
            return True, decision
        return self.wallets.update(decide_once)
