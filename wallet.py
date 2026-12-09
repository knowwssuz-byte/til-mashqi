"""Balance, approved transfers and PDF orders share one versioned ledger."""
import hashlib
import os
import re
from datetime import datetime, timezone

from accounts import AccountError, data_path, normalize_login, update_record
from telegram_auth import payment_token_ready

MAX_AMOUNT = 1_000_000_000
MAX_BALANCE = 1_000_000_000_000
REQUEST_ID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def validate_id(value):
    if not isinstance(value, str) or not REQUEST_ID.fullmatch(value):
        raise AccountError(400, 'Sahifani yangilab, qayta urinib ko‘ring.')
    return value


def amount(value, *, allow_zero=False):
    if type(value) is not int or not (0 if allow_zero else 1) <= value <= MAX_AMOUNT:
        raise AccountError(400, 'Summani butun so‘mda kiriting.')
    return value


def clean_text(value, max_length):
    if not isinstance(value, str) or len(value) > max_length:
        raise AccountError(400, f'Matn {max_length} belgidan oshmasin.')
    return ' '.join(''.join(char for char in value if char.isprintable()).split())


def empty_state():
    return {
        'settings': {'price': 0, 'card': '', 'recipient': ''},
        'wallets': {},
        'topups': {},
        'approvedTransfers': {},
    }


def empty_wallet():
    return {'balance': 0, 'orders': {}, 'credits': {}}


def wallet_for(state, login):
    return state['wallets'].get(login) or empty_wallet()


def add_funds(wallet, units):
    if wallet['balance'] + units > MAX_BALANCE:
        raise AccountError(400, 'Bu summa balans limitidan oshadi.')
    wallet['balance'] += units


def with_exam_prices(settings):
    # Older ledgers used one price for both exams.
    return {**settings, 'ieltsPrice': settings.get('ieltsPrice', settings['price']),
            'starDisplayRate': settings.get('starDisplayRate', 0)}


def payout_rate():
    value = os.environ.get('TELEGRAM_PAYOUT_UZS_PER_STAR', '')
    return int(value) if re.fullmatch(r'[0-9]{1,7}', value) else 0


def telegram_prices(settings=None):
    settings = settings or {}
    rate = settings.get('starDisplayRate', 0)

    def price(field, env, website_price):
        manual = settings.get(field)
        if manual is not None:
            return manual
        previous = os.environ.get(env, '')
        if field not in settings and re.fullmatch(r'[0-9]{1,6}', previous):
            return int(previous)
        if website_price == 0:
            return 0
        return (website_price + rate - 1) // rate if website_price is not None and rate else None

    cefr = settings.get('price')
    return (price('telegramCefrStars', 'TELEGRAM_CEFR_STARS', cefr),
            price('telegramIeltsStars', 'TELEGRAM_IELTS_STARS', settings.get('ieltsPrice', cefr)))


def payment_support(settings):
    return settings.get('telegramPaymentSupport', os.environ.get('TELEGRAM_PAYMENT_SUPPORT', ''))


def star_payment_status(settings):
    if not any(telegram_prices(settings)):
        return 'price'
    if not payment_token_ready():
        return 'token'
    if not payment_support(settings):
        return 'support'
    return 'ready'


def exam_prices(settings, login):
    if login.startswith('tg:'):
        return tuple(None if rate is None else rate * 100 for rate in telegram_prices(settings))
    return settings['price'], with_exam_prices(settings)['ieltsPrice']


def check_price(state, wallet, expected, exam, login):
    price = exam_prices(state['settings'], login)[exam == 'ielts']
    if price is None:
        raise AccountError(409, 'Telegram uchun narx hali sozlanmagan.')
    if price != expected:
        raise AccountError(409, 'PDF narxi yangilandi. Yangi narxni ko‘rib, qayta bosing.', 'price-changed')
    if wallet['balance'] + wallet.get('bonus', 0) < expected:
        raise AccountError(402, 'Balans yetarli emas. Hisobingizni to‘ldiring.', 'insufficient-balance')


class Wallets:
    def __init__(self, store):
        self.store = store
        self.path = data_path('wallet.json')

    def read(self):
        return self.store.read(self.path)[0] or empty_state()

    def update(self, operation):
        return update_record(self.store, self.path, empty_state, operation)

    def header(self, identity):
        state = self.read()
        wallet = wallet_for(state, identity.login)
        price, ielts_price = exam_prices(state['settings'], identity.login)
        return {
            'login': identity.login,
            'role': 'admin' if identity.admin else 'user',
            'balance': wallet['balance'] + wallet.get('bonus', 0),
            'price': price,
            'ieltsPrice': ielts_price,
            'telegram': identity.login.startswith('tg:'),
            'starDisplayRate': state['settings'].get('starDisplayRate', 0) if identity.login.startswith('tg:') else 0,
            'bonus': max(0, wallet.get('bonus', 0)),
        }

    def details(self, identity):
        state = self.read()
        wallet = wallet_for(state, identity.login)
        price, ielts_price = exam_prices(state['settings'], identity.login)
        telegram = identity.login.startswith('tg:')
        withdrawals = [request for request in state.get('withdrawals', {}).values()
                       if request['login'] == identity.login]
        orders = [{
            'kind': 'pdf', 'id': request_id, 'amount': -order['price'], 'at': order['at'],
        } for request_id, order in wallet['orders'].items()]
        credits = [{'kind': 'credit', **credit} for credit in wallet['credits'].values()]
        topups = [{
            'kind': 'topup', 'amount': request['amount'], 'status': request['status'],
            'at': request['at'], 'reference': request['reference'],
        } for request in state['topups'].values() if request['login'] == identity.login]
        return {
            'price': price, 'ieltsPrice': ielts_price, 'telegram': telegram,
            'starPaymentStatus': star_payment_status(state['settings']) if telegram else None,
            'card': '' if telegram else state['settings']['card'],
            'recipient': '' if telegram else state['settings']['recipient'],
            'balance': wallet['balance'] + wallet.get('bonus', 0),
            'bonus': max(0, wallet.get('bonus', 0)),
            'payoutRate': payout_rate() if telegram else 1,
            'starDisplayRate': state['settings'].get('starDisplayRate', 0) if telegram else 0,
            'withdrawals': [{key: request[key] for key in ('amount', 'status', 'at')}
                            for request in sorted(withdrawals, key=lambda item: item['at'], reverse=True)[:20]],
            'activity': sorted([*orders, *credits, *topups], key=lambda item: item['at'], reverse=True)[:30],
        }

    def settings(self):
        settings = with_exam_prices(self.read()['settings'])
        cefr, ielts = telegram_prices(settings)
        return {**settings, 'telegramCefrStars': settings.get('telegramCefrStars'),
                'telegramIeltsStars': settings.get('telegramIeltsStars'),
                'effectiveCefrStars': cefr, 'effectiveIeltsStars': ielts,
                'starPaymentStatus': star_payment_status(settings),
                'telegramPaymentSupport': payment_support(settings)}

    def set_settings(self, payload):
        price = amount(payload.get('price'), allow_zero=True)
        ielts_price = amount(payload.get('ieltsPrice', price), allow_zero=True)
        card = clean_text(payload.get('card', ''), 24).replace(' ', '')
        recipient = clean_text(payload.get('recipient', ''), 72)
        if (card or recipient) and (not re.fullmatch(r'[0-9]{16}', card) or len(recipient) < 2):
            raise AccountError(400, 'To‘lov uchun 16 raqamli karta va oluvchi nomini kiriting.')
        settings = {'price': price, 'ieltsPrice': ielts_price, 'card': card, 'recipient': recipient}

        def save(state):
            display_rate = payload.get('starDisplayRate', state['settings'].get('starDisplayRate', 0))
            next_settings = {**settings, 'starDisplayRate': amount(display_rate, allow_zero=True)}
            for key in ('telegramCefrStars', 'telegramIeltsStars'):
                if key in payload:
                    price_stars = payload[key]
                    if price_stars is not None and (type(price_stars) is not int or not 0 <= price_stars <= 1000):
                        raise AccountError(400, 'Stars narxi 0–1000 oralig‘ida bo‘lsin.')
                    next_settings[key] = price_stars
                elif key in state['settings']:
                    next_settings[key] = state['settings'][key]
            support = payload.get('telegramPaymentSupport', payment_support(state['settings']))
            support = clean_text(support, 160)
            if support and not re.fullmatch(r'@[A-Za-z][A-Za-z0-9_]{4,31}', support):
                raise AccountError(400, 'To‘lov uchun yordam kontaktini @login shaklida kiriting.')
            next_settings['telegramPaymentSupport'] = support
            state['settings'] = next_settings
            return True, next_settings

        return self.update(save)

    def topups(self):
        transfers = sorted(self.read()['topups'].values(), key=lambda item: item['at'], reverse=True)
        pending = [item for item in transfers if item['status'] == 'pending']
        recent = [item for item in transfers if item['status'] != 'pending'][:20]
        return {'requests': [*pending, *recent], 'pending': len(pending)}

    def request_topup(self, login, payload, receipt, referrer):
        request_id = validate_id(payload.get('id'))
        units = amount(payload.get('amount'))
        reference = clean_text(payload.get('reference'), 72)
        if len(reference) < 4:
            raise AccountError(400, 'Chekdagi tranzaksiya raqamini kiriting.')
        stamp = now()

        def submit(state):
            previous = state['topups'].get(request_id)
            if previous:
                if (previous['login'], previous['amount'], previous['reference'], previous.get('receipt')) == (login, units, reference, receipt):
                    return False, previous
                raise AccountError(409, 'So‘rov o‘zgargan. Formani qayta yuboring.')
            card = state['settings']['card']
            if not card:
                raise AccountError(409, 'Karta rekvizitlari hali kiritilmagan.')
            if payload.get('card') != card:
                raise AccountError(409, 'Karta rekvizitlari yangilandi. To‘lov oynasini tekshiring.')
            if any(item['login'] == login and item['status'] == 'pending'
                   and item['reference'].casefold() == reference.casefold() for item in state['topups'].values()):
                raise AccountError(409, 'Bu tranzaksiya tekshiruvga yuborilgan.')
            record = {
                'id': request_id, 'login': login, 'amount': units,
                'reference': reference, 'cardTail': card[-4:], 'status': 'pending', 'at': stamp,
                'receipt': receipt, 'referrer': referrer,
            }
            state['topups'][request_id] = record
            return True, record

        return self.update(submit)

    def topup_receipt(self, request_id):
        request = self.read()['topups'].get(validate_id(request_id))
        return request.get('receipt') if request else None

    def decide_topup(self, payload):
        request_id = validate_id(payload.get('id'))
        decision = payload.get('decision')
        if decision not in ('approved', 'rejected'):
            raise AccountError(400, 'Qarorni tanlang.')
        stamp = now()

        def decide(state):
            request = state['topups'].get(request_id)
            if request is None:
                raise AccountError(404, 'So‘rov topilmadi.')
            if request['status'] == decision:
                return False, request
            if request['status'] != 'pending':
                raise AccountError(409, 'Bu so‘rov allaqachon ko‘rib chiqilgan.')
            if decision == 'approved':
                reference = request['cardTail'] + '|' + request['reference'].casefold()
                reference_key = hashlib.sha256(reference.encode()).hexdigest()
                if reference_key in state['approvedTransfers']:
                    raise AccountError(409, 'Bu tranzaksiya uchun balans allaqachon to‘ldirilgan.')
                wallet = state['wallets'].setdefault(request['login'], empty_wallet())
                add_funds(wallet, request['amount'])
                sponsor = request.get('referrer')
                bonus = request['amount'] * 30 // 100
                if sponsor and sponsor != request['login'] and bonus:
                    other = state['wallets'].setdefault(sponsor, empty_wallet())
                    other['bonus'] = other.get('bonus', 0) + bonus
                    other['credits'][request_id] = {'amount': bonus, 'kind': 'referral', 'at': stamp}
                state['approvedTransfers'][reference_key] = request_id
            request.update(status=decision, decidedAt=stamp)
            return True, request

        return self.update(decide)

    def credit(self, accounts, payload):
        login = normalize_login(payload.get('login'))
        if not accounts.exists(login):
            raise AccountError(404, 'Bu login bilan foydalanuvchi topilmadi.')
        request_id = validate_id(payload.get('id'))
        units = amount(payload.get('amount'))
        note = clean_text(payload.get('note', ''), 100)
        stamp = now()

        def credit_user(state):
            wallet = state['wallets'].setdefault(login, empty_wallet())
            previous = wallet['credits'].get(request_id)
            if previous:
                if (previous['amount'], previous['note']) == (units, note):
                    return False, {'login': login, 'balance': wallet['balance']}
                raise AccountError(409, 'So‘rov o‘zgargan. Formani qayta yuboring.')
            add_funds(wallet, units)
            wallet['credits'][request_id] = {'amount': units, 'note': note, 'at': stamp}
            return True, {'login': login, 'balance': wallet['balance']}

        return self.update(credit_user)

    def find_order(self, login, order_id, fingerprint, price, exam='cefr'):
        state = self.read()
        wallet = wallet_for(state, login)
        order = wallet['orders'].get(order_id)
        if order is not None:
            if order['fingerprint'] != fingerprint:
                raise AccountError(409, 'Ma’lumotlar o‘zgargan. Formani qayta yuboring.')
            return order, wallet['balance'] + wallet.get('bonus', 0)
        check_price(state, wallet, price, exam, login)
        return None, wallet['balance'] + wallet.get('bonus', 0)

    def charge(self, login, order_id, prepared):
        def commit(state):
            wallet = state['wallets'].setdefault(login, empty_wallet())
            previous = wallet['orders'].get(order_id)
            if previous:
                if previous['fingerprint'] != prepared['fingerprint']:
                    raise AccountError(409, 'Ma’lumotlar o‘zgargan. Formani qayta yuboring.')
                return False, (previous, wallet['balance'] + wallet.get('bonus', 0))
            check_price(state, wallet, prepared['price'], prepared.get('exam', 'cefr'), login)
            use_paid = min(max(wallet['balance'], 0), prepared['price'])
            wallet['balance'] -= use_paid
            if use_paid < prepared['price']:
                wallet['bonus'] -= prepared['price'] - use_paid
            wallet['orders'][order_id] = prepared
            return True, (prepared, wallet['balance'] + wallet.get('bonus', 0))

        return self.update(commit)
