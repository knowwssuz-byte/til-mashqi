"""Uzbek Telegram menus, CEFR practice drafts and PDF delivery."""
from __future__ import annotations

import json
import os
import re
import secrets
import unicodedata
from datetime import date, datetime, timedelta, timezone

from cert_config import DEMO_STUDENT_ID, document_filename, new_key, pdf_url
from report import (MAX_PHOTO_BYTES, MAX_SCORE, SKILLS, PhotoError, display_date,
                    expiration_date, mean_score, page_image, practice_level, prepare_photo, preview_jpeg, render)
from samples import BUILTIN, SampleCatalog
import chat_admin
from card_trial import CARD, STARS, CARD_SCREENS, card_input, card_screen
from payments import Payments, STATUS, payload_for, quote
from wallet import PRICE, REWARD, WalletError, som

HOME, HELP, SAMPLE = '🏠 Bosh menyu', '❓ Yordam', '📄 Namuna'
NEW, BACK, CANCEL = '📝 Sertifikat tayyorlash', '⬅️ Orqaga', '✖️ Bekor qilish'
BALANCE, TOPUP, INVITE = '💰 Hisobim', '➕ Hisobni to‘ldirish', '🎁 Taklif havolam'
HISTORY, AGAIN = '📁 PDFlarim', '🔁 Oxirgi PDFni yuborish'
BUY = '✅ 30 000 so‘mga tayyorlash'
DELIVER = '📤 Xarid qilingan PDFni yuborish'
PREVIEW, EXPORT, EDIT_MENU = '👁 Ko‘rib chiqish', '📥 PDF olish', '✏️ Tahrirlash'
SKIP_PHOTO, SKIP, TODAY = '📷 Suratsiz', '⏭ O‘tkazib yuborish', '📅 Bugun'
SAMPLE_AMOUNT = '30 000 so‘m'
KEEP_PHOTO = '📷 Shu suratni qoldirish'


def buy_action(state):
    return f'{BUY} · {state["key"][:10]}'


def payment_action(stars):
    return f'⭐ To‘lash · {stars} Stars'


STEPS = ('first_name', 'last_name', 'patronymic', 'scores', 'issued', 'passport', 'photo')
EDIT = {'✏️ Ism':'first_name', '✏️ Familiya':'last_name', '✏️ Otasining ismi':'patronymic',
        '📊 Ballar':'scores', '📅 Berilgan sana':'issued', '🪪 Pasport':'passport', '📷 Surat':'photo'}
REVIEW_KEYS = [[PREVIEW, EXPORT], [EDIT_MENU], [BACK, CANCEL]]
EDIT_KEYS = [list(EDIT)[i:i+2] for i in range(0, len(EDIT), 2)] + [[BACK, CANCEL]]
PROMPTS = {
    'first_name': ('👤 Ism', 'Ismingizni yuboring. Bot ism-familiyangizni sertifikatga katta harflarda yozadi.', []),
    'last_name': ('👤 Familiya', 'Familiyangizni yuboring.', []),
    'patronymic': ('👤 Otasining ismi', 'Masalan, Anvar o‘g‘li yoki Anvar qizi. Bu qatorni bo‘sh qoldirishingiz ham mumkin.', [[SKIP]]),
    'scores': ('📊 To‘rtta ko‘nikma bali', 'Listening → Reading → Writing → Speaking\nHar biri 0–75. Shu tartibda yozing, masalan 63 58 43 57.', []),
    'issued': ('📅 Berilgan sana', 'Sanani kun.oy.yil shaklida yozing yoki bugungi sanani tanlang. Amal muddati shu sanadan 2 yilga hisoblanadi.', [[TODAY]]),
    'passport': ('🪪 Pasport seriyasi va raqami', 'Ikki lotin harfi va yetti raqamni yuboring. Masalan, AB 0012345. Bu maydonni bo‘sh qoldirish ham mumkin.', [[SKIP]]),
    'photo': ('📷 Portret', 'Rasm yuboring yoki JPG, PNG, WEBP fayl biriktiring. Suratsiz variantda bosh harflaringiz chiqadi.', [[SKIP_PHOTO]]),
}
HELP_TEXT = ('Ism va natijalaringizni «Sertifikat tayyorlash»ga kiriting. Ko‘rib chiqish bepul. '
             'Tayyor PDF uchun balansdan 30 000 so‘m yechiladi.\n\n'
             '«Orqaga» oldingi qadamga qaytaradi. «Bekor qilish» qoralamani yopadi.\n'
             '/paysupport — to‘lov bo‘yicha adminga yozish.')
ALIASES = {
    '📘 CEFR': NEW, 'CEFR': NEW, '▶️ Davom ettirish': NEW, 'Davom ettirish': NEW,
    '🔄 Yangidan boshlash': NEW, 'Yangidan boshlash': NEW, 'Qayta boshlash': NEW,
    '✅ Yangidan boshlash': NEW, '🗑 Qoralamani yopish': CANCEL,
    '⬅️ Ortga': BACK, 'Ortga': BACK, 'Orqaga': BACK, 'Bekor qilish': CANCEL,
    'Bosh menyu': HOME, '💰 Balans': BALANCE, 'Balans': BALANCE,
    '💳 Hisobni to‘ldirish': TOPUP, '⭐ Hisobni to‘ldirish': TOPUP, 'Hisobni to‘ldirish': TOPUP,
    '🎁 Do‘st taklif qilish': INVITE, 'Taklif qilish': INVITE,
    'Sertifikat tayyorlash': NEW, 'Yangi sertifikat': NEW, 'Yangi varaq': NEW,
    'Namunani ko‘rish': SAMPLE, 'Bugun': TODAY, 'Suratsiz davom etish': SKIP_PHOTO,
    '📷 Suratsiz davom etish': SKIP_PHOTO, 'Ko‘rinishini ko‘rish': PREVIEW,
    'PDF olish': EXPORT, 'PNG tayyorlash': EXPORT, '4 ta ball': '📊 Ballar',
    '🪪 Pasport seriyasi': '🪪 Pasport', 'Pasport seriyasi': '🪪 Pasport',
    '🗓 Amal qilish muddati': '📅 Berilgan sana', 'Amal qilish muddati': '📅 Berilgan sana',
    **{k.split(' ',1)[1]: k for k in EDIT},
}
SCREENS = {
    BALANCE: 'balance', TOPUP: 'topup', INVITE: 'invite', HISTORY: 'history', SAMPLE: 'sample',
    HELP: 'help', chat_admin.ADMIN: 'admin', chat_admin.PENDING: 'pending',
    chat_admin.SUPPORT: 'tickets',
}
COMMAND_SCREENS = {'/balans':'balance', '/tolov':'topup', '/taklif':'invite', '/pdfs':'history',
                   '/namuna':'sample', '/yordam':'help', '/help':'help', '/terms':'terms',
                   '/paysupport':'support', '/admin':'admin'}
ADMIN_SCREENS = {'admin','pending','tickets','reply'}


def amount_in_som(value):
    value = re.sub(r"\s*so[‘’']m$", '', value.strip(), flags=re.I)
    if not re.fullmatch(r'(?:[0-9]{1,10}|[0-9]{1,3}(?:[ .\u00a0][0-9]{3}){1,3})', value):
        raise WalletError('Summani butun so‘mda kiriting. Masalan, 30 000.')
    amount = int(re.sub(r'[^0-9]', '', value))
    if not 1 <= amount <= 300_000_000:
        raise WalletError('Summani 1 dan 300 000 000 so‘mgacha kiriting.')
    return amount


def visit(path, screen):
    section = screen.partition(':')[0]
    for index, current in enumerate(path):
        if current.partition(':')[0] == section:
            return [*path[:index],screen]
    return [*path,screen]


class InputError(ValueError):
    pass


def parse_date(value):
    try:
        if re.fullmatch(r'[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4}', value):
            day, month, year = map(int, value.split('.'))
            return date(year, month, day)
        if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise InputError('Mavjud sanani kun.oy.yil shaklida yozing, masalan 15.04.2027.')


def input_name(value):
    value = ' '.join(unicodedata.normalize('NFC', value).split())
    if not 1 <= len(value) <= 80 or not any(ch.isalpha() for ch in value):
        raise InputError('Bu maydonga 1–80 ta belgidan iborat ism yozing.')
    if any(not (ch.isalpha() or unicodedata.category(ch).startswith('M') or ch in " .-‐‑'’‘ʻʼ` ") for ch in value):
        raise InputError('Ismni harflar bilan yozing. Bo‘sh joy, chiziqcha va tutuq belgisi mumkin.')
    return value.upper()


def input_passport(value):
    if value in (SKIP, '-', '—'):
        return '—'
    compact = re.sub(r'[\s-]+', '', value)
    if not re.fullmatch(r'[A-Za-z]{2}[0-9]{7}', compact):
        raise InputError('Pasport seriyasi va raqamini to‘liq yozing, masalan AB 0012345.')
    return compact.upper()


def input_scores(value):
    parts = re.split(r'[\s,;/]+', value.strip())
    if len(parts) != 4 or not all(re.fullmatch(r'[0-9]{1,2}', p) for p in parts):
        raise InputError('To‘rtta butun ball yuboring, masalan 63 58 43 57.')
    scores = list(map(int, parts))
    if max(scores) > MAX_SCORE:
        raise InputError('Har bir ball 0 dan 75 gacha bo‘lishi kerak.')
    return scores


def get_portrait(message, api):
    images = message.get('photo') or []
    item = max(images, key=lambda p:p['width'] * p['height']) if images else message.get('document')
    if not item or not item.get('file_id'):
        raise InputError('Portret biriktiring yoki «Suratsiz»ni bosing.')
    if item.get('file_size', 0) > MAX_PHOTO_BYTES:
        raise InputError('Surat 10 MB gacha bo‘lishi kerak.')
    return prepare_photo(api.download(item['file_id']))


def next_missing(state):
    for step in STEPS:
        if step == 'photo':
            if not state.get('photo_done'):
                return step
        elif step not in state['data']:
            return step
    return 'review'


def upgrade(old, photo):
    if old.get('version') in (6, 7):
        missing = next_missing(old)
        valid = old.get('step') in (*STEPS, 'review') and (old.get('step') != 'review' or missing == 'review')
        if old.get('version') == 7 and valid:
            return old
        state = dict(old, version=7)
        if not valid:
            state.update(step=missing, editing=False, view='draft')
        if state.pop('pdf_ready', False):
            state['key'] = new_key()
        return state
    state = dict(old, version=7, key=new_key())
    state.setdefault('template', BUILTIN)
    state.setdefault('view', 'draft')
    data = dict(old.get('data', {}))
    if 'name' in data and 'first_name' not in data:
        first, _, last = data.pop('name').partition(' ')
        if first: data['first_name'] = first
        if last: data['last_name'] = last
    for field in ('first_name', 'last_name', 'patronymic'):
        if data.get(field):
            data[field] = data[field].upper()
    issued = state.pop('pending_issue', None) or data.get('issued')
    if issued:
        try:
            data.update(issued=issued, expires=expiration_date(issued))
        except ValueError:
            data.pop('issued', None)
            data.pop('expires', None)
    if 'passport' in data:
        try:
            data['passport'] = input_passport(data['passport'] or '')
        except InputError:
            del data['passport']
    state['data'] = data
    state.pop('pdf_ready', None)
    state.setdefault('editing', False)
    state.setdefault('photo_done', bool(photo) or old.get('step') == 'review')
    missing = next_missing(state)
    step = state.get('step')
    if step not in STEPS or (missing in STEPS and STEPS.index(step) > STEPS.index(missing)):
        state.update(step=missing, editing=False)
    return state


def review(data, photo):
    avg = mean_score(data['scores'])
    marks = '\n'.join(f'{en}  ·  {s} / {MAX_SCORE}' for (_,en),s in zip(SKILLS,data['scores']))
    full = ' '.join(str(data.get(k,'')) for k in ('last_name','first_name','patronymic') if data.get(k) and data[k]!='—')
    return (f'📋 Ma’lumotlarni tekshiring\n\n{full}\nPasport seriyasi va raqami  ·  {data["passport"]}\n'
            f'Surat  ·  {"yuklangan" if photo else "bosh harflar"}\n\n{marks}\n'
            f'🎯 Umumiy ball  ·  {avg} / 75  ({practice_level(avg)})\n\n'
            f'📅 Berilgan sana  ·  {display_date(data["issued"])}\n'
            f'🗓 Amal qiladi  ·  {display_date(data["expires"])} gacha (2 yil)\n\n'
            'Tuzatish uchun «Tahrirlash»ni bosing. Ko‘rib chiqish bepul. Yakuniy PDF — 30 000 so‘m. Uning havolasiga ega odam PDFni ochishi mumkin.')


def question(state, photo):
    step = state['step']
    if step == 'review':
        return review(state['data'], photo), REVIEW_KEYS
    title, text, keys = PROMPTS[step]
    if step == 'passport' and 'expires' in state['data']:
        text = f'📅 Amal qilish muddati {display_date(state["data"]["expires"])} gacha.\n\n{text}'
    saved = state['data'].get(step)
    if step=='photo' and photo:
        keys = [[KEEP_PHOTO],*keys]
    elif saved is not None and saved != '—':
        label = ' '.join(map(str,saved)) if step=='scores' else display_date(saved) if step=='issued' else saved
        keys = [[label],*keys]
    progress = 'Tahrirlash' if state['editing'] else f'{STEPS.index(step)+1}/{len(STEPS)}'
    return f'{title}  ·  {progress}\n\n{text}', keys+[[BACK, CANCEL]]


def accept(state, photo, message, value, api):
    step, data = state['step'], state['data']
    editing = state['editing']
    existed = state.get('photo_done') if step == 'photo' else step in data
    previous = photo if step == 'photo' else data.get(step)
    if step in ('first_name','last_name','patronymic'):
        data[step] = '—' if step == 'patronymic' and value in (SKIP,'-','—') else input_name(value)
    elif step == 'scores':
        data[step] = input_scores(value)
    elif step == 'passport':
        data[step] = input_passport(value)
    elif step == 'issued':
        start = datetime.now(timezone(timedelta(hours=5))).date() if value == TODAY else parse_date(value)
        if start.year > date.max.year - 2:
            raise InputError('Ikki yillik amal muddatini hisoblash uchun yil 9997 dan oshmasligi kerak.')
        issued = start.isoformat()
        data.update(issued=issued, expires=expiration_date(issued))
    elif step == 'photo':
        if value != KEEP_PHOTO or photo is None:
            photo = None if value in (SKIP_PHOTO,'-') else get_portrait(message,api)
        state['photo_done'] = True
    current = photo if step == 'photo' else data.get(step)
    if state.pop('pdf_ready', False) or (existed and previous != current):
        state['key'] = new_key()
    following = (*STEPS, 'review')[STEPS.index(step)+1]
    state.update(step=next_missing(state) if editing else following, editing=False)
    return photo


class Dialog:
    def __init__(self, db, api, archive, origin, bot_id=None):
        self.db, self.api, self.archive, self.origin = db, api, archive, origin
        self.payments = Payments(archive, bot_id or getattr(api, "bot_id", "0"))
        db.executescript('''
            CREATE TABLE IF NOT EXISTS drafts (chat_id INTEGER PRIMARY KEY, state TEXT NOT NULL, photo BLOB);
            CREATE TABLE IF NOT EXISTS student_ids (code TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS chat_navigation (chat_id INTEGER PRIMARY KEY, path TEXT NOT NULL);
        ''')

    @property
    def catalog(self):
        return SampleCatalog(self.archive, self.origin)

    def new_state(self):
        current, _ = self.catalog.current()
        for _ in range(24):
            code = f'23BBA1{secrets.randbelow(1_000_000):06d}XN'
            if code != DEMO_STUDENT_ID and self.reserve(code):
                return dict(version=7, step=STEPS[0], view='draft', editing=False, key=new_key(),
                            data={'student_id':code}, photo_done=False, template=current['template'])

        raise InputError('Yangi raqam olish uchun bir ozdan keyin yana urining.')

    def reserve(self, code):
        return self.db.execute('INSERT OR IGNORE INTO student_ids VALUES (?)',(code,)).rowcount > 0

    def load(self, chat):
        row = self.db.execute('SELECT state,photo FROM drafts WHERE chat_id=?',(chat,)).fetchone()
        return (json.loads(row[0]),row[1]) if row else None

    def save(self, chat, state, photo):
        self.db.execute('INSERT OR REPLACE INTO drafts VALUES (?,?,?)',(chat,json.dumps(state,ensure_ascii=False),photo))

    def clear(self, chat):
        self.db.execute('DELETE FROM drafts WHERE chat_id=?',(chat,))

    def prompt(self, chat, state, photo, note=''):
        text, keys = question(state,photo)
        self.api.message(chat, f'{note}\n\n{text}' if note else text, keys)

    def load_navigation(self, chat):
        row = self.db.execute('SELECT path FROM chat_navigation WHERE chat_id=?', (chat,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_navigation(self, chat, path):
        self.db.execute('INSERT OR REPLACE INTO chat_navigation VALUES (?,?)', (chat,json.dumps(path)))

    def home_keys(self, chat):
        rows = [[NEW], [TOPUP, BALANCE], [INVITE, HISTORY], [SAMPLE]]
        if chat_admin.admin_id(self.payments) == chat:
            rows.append([chat_admin.ADMIN])
        return rows

    def render_draft(self, state, photo, *, preview=False):
        base = self.catalog.asset(state.get('template',BUILTIN),'base.pdf')
        url = self.origin.rstrip('/') + '/namuna.pdf' if preview else pdf_url(self.origin,state['key'])
        return render(state['data'], photo, url, base=base)

    def balance(self, chat):
        account = self.payments.wallet.summary(chat)
        lines = [f'💰 Balansingiz: {som(account["balance"])}',f'Bitta namuna PDF: {som(PRICE)}.']
        for rid in account.get('receipts', [])[:3]:
            receipt = self.payments.get(rid)
            lines.append(f'🧾 {som(receipt.get("credit", PRICE))} · {STATUS[receipt["state"]]}')
        return self.api.message(chat, '\n'.join(lines), [[TOPUP], [BACK]])

    def referral(self, chat):
        account = self.payments.wallet.summary(chat)
        earned = [e for e in account['entries'].values() if e['kind'] == 'bonus' and e['amount'] > 0]
        username = getattr(self.api, 'username', None) or os.environ.get('BOT_USERNAME', 'testgabot').lstrip('@')
        link = f'https://t.me/{username}?start=r_{chat}'
        return self.api.message(chat, f'🎁 Taklif havolangiz\n{link}\n\n'
            f'Yangi do‘stingiz shu havola bilan kirib, {som(PRICE)}ga hisobini to‘ldirsa yoki birinchi PDFini olsa, '
            f'balansingizga {som(REWARD)} yoziladi. Har bir do‘st uchun bir marta.\n\n'
            f'Mukofot olingan takliflar: {len(earned)}\nJami bonus: {som(sum(e["amount"] for e in earned))}',
            [[BACK]])

    def terms(self):
        return ('Bu CEFR mashqi uchun namuna PDF. Har bir yangi PDF 30 000 so‘m ichki balansdan yechiladi. '
                'Oldindan ko‘rish va sotib olingan PDFni qayta yuklash bepul. '
                'Telegram Stars to‘lov chekini admin tekshiradi. Tasdiqlansa balansga yoziladi, rad etilsa Stars qaytariladi. '
                'Bonus ham, to‘ldirilgan balans ham shu botdagi PDFlar uchun ishlatiladi. To‘lov bo‘yicha yordam: /paysupport.')

    def invoice(self, chat, amount, stars):
        self.api.call('sendInvoice', {'chat_id':chat, 'title':'CEFR mashqi uchun balans',
            'description':f'Admin chekni tasdiqlagach, hisobingizga {som(amount)} qo‘shiladi.',
            'payload':payload_for(chat, stars, self.api.invoice_key, amount),
            'currency':'XTR', 'provider_token':'', 'prices':[{'label':som(amount), 'amount':stars}],
            'start_parameter':'hisob'})

    def history(self, chat, resend=False, page=1):
        account = self.payments.wallet.summary(chat)
        orders = [(key[4:], item) for key,item in account['entries'].items() if item['kind']=='pdf']
        orders.reverse()
        if not orders:
            return self.api.message(chat,'📁 Hozircha sotib olingan PDF yo‘q.', [[BACK]])
        if resend:
            key = orders[0][0]
            self.payments.wallet.finish(chat, key)
            content = self.archive.read_pdf(key)
            if content is None: raise RuntimeError('Purchased PDF is unavailable.')
            from certificate_http import download_filename
            return self.api.document(chat, download_filename(content), content,
                f'📄 Oxirgi PDFingiz · qayta yuklash bepul.\n{pdf_url(self.origin,key)}', [[BACK]])
        pages = (len(orders)+4)//5
        page = min(max(1, page), pages)
        lines = [f'📁 PDFlarim · {page}/{pages}']
        for key,item in orders[(page-1)*5:page*5]:
            if not item['ready']:
                self.payments.wallet.finish(chat, key)
            date_text = datetime.fromisoformat(item['at']).astimezone(timezone(timedelta(hours=5))).strftime('%d.%m.%Y %H:%M')
            lines.append(f'{date_text} · Namuna PDF\n{pdf_url(self.origin,key)}')
        keys = [[AGAIN]]
        if pages > 1:
            keys.append([f'📁 Sahifa {n}' for n in (page-1,page+1) if 1 <= n <= pages])
        return self.api.message(chat, '\n\n'.join(lines), keys+[[BACK]])

    def checkout(self, chat, state):
        account = self.payments.wallet.summary(chat)
        paid = 'pdf:' + state['key'] in account['entries']
        enough = account['balance'] >= PRICE
        if paid:
            return self.api.message(chat, 'Bu buyurtma uchun to‘lov hisobga olingan. PDFni bepul qayta yuborishingiz mumkin.',
                                    [[DELIVER], [BACK, CANCEL]])
        text = (f'📥 Yakuniy namuna PDF · {som(PRICE)}\nBalansingiz: {som(account["balance"])}.\n\n'
                + ('Tasdiqlasangiz PDF tayyorlanadi. Keyin «PDFlarim»dan bepul qayta olasiz.' if enough
                   else 'PDF olish uchun hisobingizni to‘ldiring. Kiritgan ma’lumotlaringiz saqlanadi.'))
        return self.api.message(chat, text, [[buy_action(state)] if enough else [TOPUP], [BACK, CANCEL]])

    def export(self, chat, state, photo):
        key, data = state['key'], state['data']
        try:
            self.payments.wallet.order(chat, key, lambda:self.render_draft(state,photo))
        except WalletError as exc:
            return self.api.message(chat, str(exc), [[TOPUP], [BACK, CANCEL]])
        content = self.archive.read_pdf(key)
        if content is None: raise RuntimeError('Purchased PDF is unavailable.')
        self.api.document(chat, document_filename(data), content,
                          f'✅ CEFR namuna sertifikatingiz tayyor, {data["first_name"]}!\n🔗 {pdf_url(self.origin,key)}',
                          self.home_keys(chat))
        self.clear(chat)
        self.save_navigation(chat, ['home'])

    def draw(self, chat, path, state, photo, name='', note=''):
        screen, _, detail = path[-1].partition(':')
        def reply(text, keys=None):
            self.api.message(chat, (note + '\n\n' if note else '') + text, keys or [[BACK]])

        if screen == 'home':
            name = ' '.join(name.split())[:45]
            greeting = f'Assalomu alaykum, {name}!' if name else 'Assalomu alaykum!'
            return reply(f'{greeting}\n\nCEFR mashqi uchun namuna sertifikati tayyorlang. '
                         f'Ko‘rib chiqish bepul. Bitta PDF {som(PRICE)}.', self.home_keys(chat))
        if screen in ('draft','field') and state:
            return self.prompt(chat,state,photo,note)
        if screen == 'edit' and state:
            return reply('Qaysi ma’lumotni o‘zgartirasiz?', EDIT_KEYS)
        if screen == 'preview' and state:
            image = preview_jpeg(page_image(self.render_draft(state,photo,preview=True), 1.2))
            return self.api.photo(chat,image,'Bepul ko‘rinish. Shaxsiy QR-kod tayyor PDFga qo‘shiladi.',[[EXPORT],[BACK, CANCEL]])
        if screen == 'checkout' and state:
            return self.checkout(chat,state)
        if screen == 'balance':
            return self.balance(chat)
        if screen == 'invite':
            return self.referral(chat)
        if screen == 'history':
            return self.history(chat,page=int(detail or 1))
        if screen == 'sample':
            return self.api.document(chat,'CEFR_namuna.pdf',self.catalog.current_example('show.pdf'),
                                     'Bepul CEFR namunasi',[[BACK]])
        if screen == 'support':
            return reply('To‘lov bo‘yicha savolingizni shu yerga yozing. Admin javobi shu chatga keladi.')
        if screen == 'help':
            return reply(HELP_TEXT)
        if screen == 'terms':
            return reply(self.terms())
        if screen == 'topup' and self.test_server:
            return reply('Hisobni qanday to‘ldirasiz? Sinov mablag‘lari ishlatiladi.',
                         [[CARD, STARS], [BACK]])
        if screen in ('topup','stars'):
            rate = self.payments.rate()
            if not rate:
                return reply('Admin Stars narxini belgilagach, hisobni to‘ldirish ochiladi. Murojaat uchun /paysupport.')
            return reply(f'Balansingizga qancha qo‘shmoqchisiz? Summani so‘mda kiriting.\n'
                         f'{som(PRICE)} uchun {rate} ⭐.', [[SAMPLE_AMOUNT], [BACK]])
        if screen == 'quote':
            amount, stars = map(int,detail.split(':'))
            return reply(f'Balansga {som(amount)} tushadi. To‘lov {stars} ⭐.\n\n{self.terms()}\n\n'
                         'Shartlarga rozi bo‘lsangiz, «To‘lash»ni bosing.', [[payment_action(stars)], [BACK]])
        if screen == 'invoiced':
            return reply('Telegram to‘lov oynasini yuqoridagi hisobdan oching. To‘langach, chek adminga avtomatik keladi.',
                         [[BALANCE], [BACK]])
        if screen == 'admin':
            return reply('Bot administratori', [[chat_admin.PENDING],[chat_admin.SUPPORT],[BACK]])
        if screen == 'pending':
            return chat_admin.queue(self.payments,self.api,chat)
        if screen == 'tickets':
            rows = [r for r in self.payments.tickets() if r['status'] != 'answered']
            page = min(int(detail or 0),max(0,(len(rows)-1)//6))
            keys = [[f'💬 #{r["uid"]}'] for r in rows[page*6:page*6+6]]
            pager = [f'💬 Sahifa {i+1}' for i in (page-1,page+1) if 0 <= i and i*6<len(rows)]
            return reply(f'Javob kutayotgan murojaatlar soni {len(rows)}.' if rows else 'Yangi murojaat yo‘q.',
                         keys + ([pager] if pager else []) + [[BACK]])
        if screen == 'reply':
            uid, _, at = detail.partition(':')
            ticket = next((r for r in self.payments.tickets() if r['uid']==int(uid) and r['at']==at),None)
            return reply(f'#{uid}\n{ticket["question"]}\n\nJavobingizni yozing.' if ticket else 'Murojaat yangilangan.')
        if self.test_server and screen in CARD_SCREENS:
            return card_screen(self,chat,screen,detail,reply)
        return reply('Bosh menyu',self.home_keys(chat))

    @property
    def test_server(self):
        return getattr(self.api,'test_server',False) is True

    def handle(self, message, *, existing_chat=False, account_known=False):
        info = message.get('chat') or {}
        chat = info.get('id')
        if info.get('type') != 'private' or type(chat) is not int or chat <= 0:
            return
        value = (message.get('text') or '').strip()
        command = value.split(maxsplit=1)[0].split('@',1)[0].lower() if value.startswith('/') else ''
        arg = value.split(maxsplit=1)[1] if command and len(value.split(maxsplit=1))>1 else ''
        action = ALIASES.get(value,value)
        name = (message.get('from') or {}).get('first_name') or info.get('first_name') or ''
        row = self.load(chat)
        state, photo = row if row else (None,None)
        if row:
            updated = upgrade(state,photo)
            if updated is not state:
                self.save(chat,updated,photo)
            state = updated
        if not account_known:
            ref = re.fullmatch(r'r_([1-9][0-9]{0,15})',arg) if command=='/start' else None
            self.payments.wallet.join(chat,int(ref.group(1)) if ref and not existing_chat and not row else None)
        path = self.load_navigation(chat)
        if not path:
            path = ['home']
            if state and state.get('view','draft') in ('checkout','draft'):
                path.append('draft')
                if state.get('view') == 'checkout' and state['step'] == 'review':
                    path.append('checkout')
                elif state.get('editing'):
                    path.extend(['edit','field'])
        screen, _, detail = path[-1].partition(':')

        authorized = None

        def is_admin():
            nonlocal authorized
            if authorized is None:
                authorized = (message.get('from') or {}).get('id') == chat and chat_admin.admin_id(self.payments) == chat
            return authorized

        def show(next_path, note=''):
            destination = next_path[-1].partition(':')[0]
            if destination in ('rate','testcard'):
                next_path, destination = ['home','admin'], 'admin'
            if destination in ADMIN_SCREENS and not is_admin():
                next_path, note = ['home'], 'Bu bo‘lim faqat admin uchun.'
            self.save_navigation(chat,next_path)
            return self.draw(chat,next_path,state,photo,name,note)

        def go(target, note=''):
            return show(visit(path,target),note)

        def back():
            return show(path[:-1] or ['home'])

        if command == '/id' or (command == '/start' and arg == 'id'):
            if command == '/start':
                return show(['home'],f'Telegram ID raqamingiz · {chat}')
            return self.api.message(chat,f'Telegram ID raqamingiz\n{chat}',self.home_keys(chat) if screen == 'home' else None)
        if command == '/start' or action == HOME:
            return show(['home'])
        if command == '/bekor' or action == CANCEL:
            if 'topup' in path and screen in {'topup','stars','quote','invoiced','cardamount','cardpay','proof'}:
                return show(path[:path.index('topup')] or ['home'])
            self.clear(chat)
            state, photo = None, None
            return show(['home'],'Qoralama bekor qilindi.' if row else '')
        if action == NEW or command in ('/yangi','/cefr','/davom'):
            if not state:
                state = self.new_state()
                self.save(chat,state,None)
            target = ['home','draft']
            if state.get('editing'):
                target.extend(['edit','field'])
            return show(target)
        target = SCREENS.get(action) or COMMAND_SCREENS.get(command)
        old_settings = screen in ('rate','testcard') or action in ('⭐ Stars narxi','💳 Sinov kartasi')
        if old_settings and not target:
            target = 'admin'
        if (target in ADMIN_SCREENS or screen in ADMIN_SCREENS) and not is_admin():
            return show(['home'], 'Bu bo‘lim faqat admin uchun.')
        if old_settings and target == 'admin':
            return show(['home','admin'], 'Sozlamalar saytdagi admin panelida boshqariladi.')
        if command == '/ortga' or action == BACK:
            if screen == 'field' and state:
                state.update(step='review',editing=False)
                self.save(chat,state,photo)
            elif screen == 'draft' and state and state['step'] != STEPS[0]:
                state['step'] = (*STEPS,'review')[(*STEPS,'review').index(state['step'])-1]
                self.save(chat,state,photo)
                return show(path)
            return back()
        if target == 'support' and arg:
            try:
                self.payments.support(chat,arg)
            except WalletError as err:
                return go('support',str(err))
            return show(['home'], 'Murojaatingiz yuborildi.')
        if target:
            return go(target)
        if command == '/oxirgi' or action == AGAIN:
            self.save_navigation(chat,visit(path,'history'))
            return self.history(chat,resend=True)
        page = re.fullmatch(r'📁 Sahifa ([1-9][0-9]{0,5})', action)
        if page and screen == 'history':
            return show([*path[:-1],f'history:{page[1]}'])
        if command:
            return show(path,'Buyruqlar uchun /yordam.')
        if screen == 'support':
            try:
                self.payments.support(chat,value)
            except WalletError as err:
                return show(path,str(err))
            return show(path[:-1] or ['home'],'Murojaatingiz yuborildi.')
        if screen == 'tickets':
            page = re.fullmatch(r'💬 Sahifa ([1-9][0-9]{0,5})',action)
            if page:
                return show([*path[:-1],f'tickets:{int(page[1])-1}'])
            choice = re.fullmatch(r'💬 #([1-9][0-9]{0,15})',action)
            ticket = next((r for r in self.payments.tickets() if choice and r['uid']==int(choice[1]) and r['status']!='answered'),None)
            return go(f'reply:{ticket["uid"]}:{ticket["at"]}') if ticket else show(path)
        if screen == 'reply':
            uid, _, at = detail.partition(':')
            try:
                self.payments.reply(int(uid),at,value,self.api)
            except WalletError as err:
                return show(path,str(err))
            return show(path[:-1], 'Javob yuborildi.')
        if self.test_server and screen in CARD_SCREENS | {'topup'}:
            return card_input(self,chat,message,action,screen,detail,path,go,show)
        if screen in ('topup','stars'):
            try:
                rate = self.payments.rate()
                if not rate:
                    return show(path)
                amount = amount_in_som(value)
                stars = quote(amount,rate)
            except WalletError as err:
                return show(path,str(err))
            return go(f'quote:{amount}:{stars}')
        if screen == 'quote':
            amount, stars = map(int,detail.split(':'))
            if action == payment_action(stars):
                self.invoice(chat,amount,stars)
                return show([*path[:-1], 'invoiced'])
            return show(path)
        if screen == 'checkout' and state and state['step'] == 'review':
            if action == buy_action(state) or (action == DELIVER and 'pdf:'+state['key'] in self.payments.wallet.account(chat)['entries']):
                return self.export(chat,state,photo)
            return show(path)
        if screen == 'edit' and state and action in EDIT:
            state.update(step=EDIT[action],editing=True)
            self.save(chat,state,photo)
            return go('field')
        if screen in ('draft','preview') and state and state['step']=='review':
            if action == EXPORT:
                return go('checkout')
            if action == PREVIEW:
                return go('preview')
            if action == EDIT_MENU:
                return go('edit')
            return show(path)
        if screen in ('draft','field') and state:
            try:
                option = action if action in (SKIP,TODAY,SKIP_PHOTO) else value
                photo = accept(state,photo,message,option,self.api)
            except (InputError,PhotoError) as err:
                return self.prompt(chat,state,photo,f'⚠️ {err}')
            self.save(chat,state,photo)
            return show(['home','draft'] if screen=='field' else path)
        return show(path)
