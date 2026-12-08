"""ID-authorized Telegram inbox for payment decisions and customer questions."""
from __future__ import annotations

import base64
import os
import re
import time

from cloud_store import Conflict
from wallet import PRICE, WalletError, change, som

ADMIN = '⚙️ Admin'
PENDING = '🧾 Kutilayotgan cheklar'
SUPPORT = '💬 Murojaatlar'
PAGE = 6


def parse_admin_id(value):
    if value is None:
        return None
    raw = str(value).strip() if type(value) in (str,int) else ''
    if not re.fullmatch(r'[1-9][0-9]{0,15}',raw) or int(raw) >= 2**52:
        raise ValueError('Telegram ID raqamini musbat butun son bilan kiriting. Raqamni botdagi /id buyrug‘idan olasiz.')
    return int(raw)


def effective_admin(row):
    # A saved assignment, including an explicit revocation, takes precedence
    # over the installation's previous environment or paired account.
    if row is not None and row.get('source') == 'web':
        return row['uid']
    try:
        fallback = parse_admin_id(os.environ.get('TESTGABOT_ADMIN_ID') or None)
    except ValueError:
        fallback = None
    return fallback or (row or {}).get('uid')


def admin_id(payments):
    row, _ = payments.store.read(payments.prefix + 'telegram-admin.json')
    return effective_admin(row)


def set_admin_id(payments, value, previous):
    uid, expected = parse_admin_id(value), parse_admin_id(previous)

    def assign(row):
        current = effective_admin(row)
        if current != expected and current != uid:
            raise Conflict('Telegram administratori boshqa oynada almashtirilgan.')
        return {'uid':uid, 'source':'web'}

    row = change(payments.store,payments.prefix+'telegram-admin.json',assign)
    return row['uid']


def inline(text, data):
    return {'text':text,'callback_data':data}


def pack(rid):
    return base64.urlsafe_b64encode(bytes.fromhex(rid)).rstrip(b'=').decode()


def unpack(value):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{43}',value):
        raise WalletError('Chek topilmadi.')
    raw=base64.urlsafe_b64decode(value+'=')
    if len(raw)!=32 or pack(raw.hex())!=value:
        raise WalletError('Chek topilmadi.')
    return raw.hex()


def send_inline(api, uid, text, keys, message_id=None):
    params = {'chat_id':uid, 'text':text, 'reply_markup':{'inline_keyboard':keys}}
    if message_id is None:
        return api.call('sendMessage',params)
    try:
        return api.call('editMessageText',{**params,'message_id':message_id})
    except Exception as err:
        if not getattr(err,'message_unchanged',False):
            raise


def receipt_card(row, *, confirm_refund=False):
    from payments import STATUS
    rid, state = pack(row['id']), row['state']
    credit = row.get('credit',PRICE)
    text = (f'🧾 Telegram cheki · {row["stars"]} ⭐\nHisob: {row["uid"]}\n'
            f'Balansga: {som(credit)}\nHolat: {STATUS[state]}\nChek raqami: {row["charge"]}')
    manual = row.get('method') == 'card_test'
    if manual:
        text = (f'🧾 Sinov karta cheki · {som(credit)}\nHisob {row["uid"]}\n'
                f'Karta oxiri {row["card"][-4:]}\nHolat · {STATUS[state]}')
        if confirm_refund and state == 'pending':
            return text + '\n\nChek rad etilsinmi?', [[inline('Ha, rad etish','ta:r:'+rid),inline('Orqaga','ta:v:'+rid)]]
    if confirm_refund and state in ('pending','unmatched','refunding'):
        return text + f'\n\n{row["stars"]} ⭐ xaridorga qaytarilsinmi?', [[
            inline('Ha, Starsni qaytarish','ta:r:'+rid),inline('Orqaga','ta:v:'+rid)]]
    keys = []
    if state in ('pending','approving'):
        keys.append([inline('✅ Tasdiqlash','ta:a:'+rid)])
    if state in ('pending','unmatched','refunding'):
        keys.append([inline('✖️ Rad etish' if manual else '↩️ Starsni qaytarish','ta:f:'+rid)])
    return text, keys


def show_receipt(api, owner, row, message=None, confirm_refund=False):
    text, keys = receipt_card(row,confirm_refund=confirm_refund)
    message = message or {}
    if row.get('method') != 'card_test':
        return send_inline(api,owner,text,keys,message.get('message_id'))
    if not getattr(api,'test_server',False):
        raise WalletError('Bu chek Telegram sinov serveriga tegishli.')
    params = {'chat_id':owner,'caption':text,'reply_markup':{'inline_keyboard':keys}}
    if message.get('photo') or message.get('document'):
        try:
            return api.call('editMessageCaption',{**params,'message_id':message['message_id']})
        except Exception as err:
            if not getattr(err,'message_unchanged',False):
                raise
            return
    proof = row['proof']
    return api.call('sendPhoto' if proof['kind']=='photo' else 'sendDocument',
                    {**params,proof['kind']:proof['file_id']})


def alert(payments, row, api):
    if row['state'] not in ('pending','unmatched'):
        return
    owner = admin_id(payments)
    if not owner:
        return
    path = payments.receipt_path(row['id'])
    latest, tag = payments.store.read(path)
    if latest['state'] not in ('pending','unmatched') or latest.get('admin_notified') == owner:
        return
    if latest.get('admin_sending_until',0)>time.time():
        raise Conflict('Admin notification in progress.')
    payments.store.put(path,dict(latest,admin_sending_until=time.time()+25),tag)
    try:
        owner = admin_id(payments)
        if owner and latest.get('admin_notified') != owner:
            show_receipt(api,owner,latest)
    except Exception as err:
        change(payments.store,path,lambda current: dict(current,admin_sending_until=0))
        if getattr(err,'code',None) not in (400,403):
            raise
        return
    change(payments.store,path,lambda current:dict(current,admin_notified=owner,admin_sending_until=0))


def queue(payments, api, uid, page=0, message_id=None):
    rows=[r for r in payments.dashboard()['receipts'] if r['state'] not in ('approved','refunded','rejected')]
    page=min(max(0,page),max(0,(len(rows)-1)//PAGE))
    keys=[[inline(f'{som(r.get("credit",PRICE))} · {r["uid"]}', 'ta:v:'+pack(r['id']))] for r in rows[page*PAGE:(page+1)*PAGE]]
    pages=[]
    if page: pages.append(inline('←','ta:q:'+str(page-1)))
    if (page+1)*PAGE<len(rows):pages.append(inline('→','ta:q:'+str(page+1)))
    if pages: keys.append(pages)
    return send_inline(api,uid,f'🧾 Kutilayotgan cheklar: {len(rows)}.' if rows else 'Kutilayotgan chek yo‘q.',keys,message_id)


def callback(query, api, payments):
    user = (query.get('from') or {}).get('id')
    message = query.get('message') or {}
    chat = message.get('chat') or {}
    raw = query.get('data') or ''
    authorized = chat.get('type') == 'private' and type(user) is int and user == chat.get('id') and user == admin_id(payments)
    info={'callback_query_id':query['id']}
    if not authorized: info.update(text='Bu amal faqat admin uchun.',show_alert=True)
    try:
        api.call('answerCallbackQuery',info)
    except Exception as err:
        if getattr(err,'code',None)!=400: raise
    if not authorized or user != admin_id(payments):
        return
    try:
        prefix,op,item = raw.split(':',2)
        if prefix != 'ta': return
        mid = message['message_id']
        if op=='q' and re.fullmatch(r'[0-9]{1,7}',item):
            return queue(payments,api,user,int(item),mid)
        rid=unpack(item)
        if op in ('a','r'):
            row=payments.decide(rid, 'approve' if op=='a' else 'refund', api)
        elif op in ('v','f'):
            row=payments.get(rid)
        else:
            return
        show_receipt(api,user,row,message,confirm_refund=op=='f')
    except (ValueError,KeyError) as err:
        api.message(user,str(err) if isinstance(err,WalletError) else 'Tugma eskirgan. /admin orqali chekni oching.')
    except Exception as err:
        if getattr(err,'code',None) in (400,403):
            api.message(user,'Telegramdagi xabar eskirgan. /admin orqali chek holatini tekshiring.')
        else:
            raise
