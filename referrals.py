"""Account-scoped summaries derived from the same ledger as deposits and payouts."""
import io


def qr_png(link):
    from reportlab.graphics.barcode import qrencoder
    from PIL import Image
    code = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    code.addData(link)
    code.make()
    size = code.getModuleCount() + 8
    grid = Image.new('L', (size, size), 255)
    for y, row in enumerate(code.modules):
        for x, dark in enumerate(row):
            if dark:
                grid.putpixel((x + 4, y + 4), 0)
    out = io.BytesIO()
    grid.resize((size * 12, size * 12), Image.Resampling.NEAREST).save(out, 'PNG')
    return out.getvalue()


def summary(state, wallet, login, withdrawals, rate):
    telegram = login.startswith('tg:')
    payers = set()
    refunded = set()
    for record in state['topups'].values():
        if record.get('referrer') == login and record['status'] == 'approved':
            payers.add(record['login'])
    for key, record in state.get('starPayments', {}).items():
        if record.get('referrer') != login:
            continue
        if record['refunded']:
            refunded.add(key)
        else:
            payers.add(record['login'])
    earned = count = 0
    history = []
    for key, credit in wallet['credits'].items():
        if credit.get('kind') != 'referral':
            continue
        if key not in refunded:
            earned += credit['amount']
            count += 1
        history.append({'kind': 'reward', 'amount': credit['amount'], 'at': credit['at'],
                        'percent': credit.get('percent', 30), 'status': 'cancelled' if key in refunded else 'earned'})
    pending = paid = 0
    for item in withdrawals:
        if item['status'] == 'pending':
            pending += item['payout']
        elif item['status'] == 'paid':
            paid += item['payout']
        history.append({'kind': 'payout', 'amount': item['amount'], 'payout': item['payout'],
                        'at': item['at'], 'status': item['status'], 'tail': item['card'][-4:]})
    bonus = wallet.get('bonus', 0)
    balance = wallet['balance'] + bonus
    return {'login': login, 'telegram': telegram, 'balance': balance,
            'available': max(0, min(bonus, balance)), 'rate': rate,
            'payers': len(payers), 'count': count, 'earned': earned, 'pending': pending, 'paid': paid,
            'history': sorted(history, key=lambda row: row['at'], reverse=True)}
