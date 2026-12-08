"""Manual receipt flow for Telegram's isolated test server, using fictional card numbers."""
import re

from cloud_store import Conflict
from wallet import WalletError, change, som

CARD, STARS = '💳 Karta orqali', '⭐ Telegram Stars'
SENT = '✅ To‘ldirdim'
CARD_SCREENS = {'cardamount','cardpay','proof'}


def card_number(payments):
    row, _ = payments.store.read(payments.prefix + 'test-card.json')
    return (row or {}).get('number')


def set_card(payments, value, previous):
    number = ''.join(value.split()) if isinstance(value,str) else ''
    if not re.fullmatch(r'0000[0-9]{12}',number):
        raise ValueError('0000 bilan boshlanadigan 16 xonali sinov karta raqamini kiriting.')

    def save(old):
        current = (old or {}).get('number')
        if current != previous and current != number:
            raise Conflict('Sinov kartasi boshqa oynada almashtirilgan.')
        return {'number':number}

    return change(payments.store,payments.prefix+'test-card.json',save)['number']


def card_screen(dialog, chat, screen, detail, reply):
    from dialog import BACK, SAMPLE_AMOUNT
    if screen == 'cardamount':
        if not card_number(dialog.payments):
            return reply('Admin sinov kartasini kiritgach, bu usul ochiladi.')
        return reply('Sinov hisobiga qancha qo‘shmoqchisiz? Summani so‘mda kiriting.', [[SAMPLE_AMOUNT],[BACK]])
    if screen == 'proof':
        return reply('Sinov chekini rasm yoki PDF qilib yuboring. Chekni admin ko‘radi.')
    amount, number = detail.split(':')
    display = ' '.join(number[i:i+4] for i in range(0,16,4))
    return reply(f'Sinov kartasi\n{display}\nSumma {som(int(amount))}.\n\nHaqiqiy pul o‘tkazmang. Sinov chekini yuborish uchun «To‘ldirdim»ni bosing.', [[SENT],[BACK]])


def proof_file(message):
    photos = message.get('photo') or []
    if photos:
        item = max(photos,key=lambda photo:photo.get('width',0)*photo.get('height',0))
        kind = 'photo'
    else:
        item = message.get('document') or {}
        if item.get('mime_type') not in ('application/pdf','image/jpeg','image/png','image/webp'):
            raise WalletError('Chekni rasm yoki PDF shaklida yuboring.')
        kind = 'document'
    if not item.get('file_id') or not item.get('file_unique_id') or item.get('file_size',0)>10_000_000:
        raise WalletError('10 MB gacha bo‘lgan chek rasmini yoki PDF faylini yuboring.')
    return {'kind':kind,'file_id':item['file_id'],'unique':item['file_unique_id']}


def card_input(dialog, chat, message, action, screen, detail, path, go, show):
    from dialog import amount_in_som
    from chat_admin import alert
    if not dialog.test_server:
        raise ValueError('Test server required.')
    if screen == 'topup':
        target = {CARD:'cardamount', STARS:'stars'}.get(action)
        return go(target) if target else show(path)
    if screen == 'cardamount':
        card = card_number(dialog.payments)
        if not card:
            return show(path)
        try:
            amount = amount_in_som(action)
        except WalletError as err:
            return show(path,str(err))
        return go(f'cardpay:{amount}:{card}')
    if screen == 'cardpay':
        return go('proof:'+detail) if action == SENT else show(path)
    try:
        proof = proof_file(message)
        amount, card = detail.split(':')
        row = dialog.payments.test_card_receipt(chat,int(amount),card,proof)
    except WalletError as err:
        return show(path,str(err))
    alert(dialog.payments,row,dialog.api)
    dialog.payments.notify(row,dialog.api)
    # A submitted receipt is a completed request. Back must not re-submit it.
    return show([*path[:path.index('topup')], 'balance'] if 'balance' not in path else path[:path.index('balance')+1])
