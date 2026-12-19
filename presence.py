"""Short-lived page presence for authenticated Freeget users."""
import re
import time
from urllib.parse import unquote

from accounts import ADMIN, USERNAME, AccountError, data_path, update_record

TTL = 270  # Allow one missed 120-second heartbeat.
TELEGRAM = re.compile(r'tg:[1-9][0-9]{0,15}')
TAB = re.compile(r'[a-f0-9]{32}')


def user_directory(store):
    # Enumerate filenames only. Never fetch credentials or session records for this list.
    prefix = data_path('users/')
    users = set()
    for item in store.list_items(prefix):
        path = unquote(item['pathname'])
        if not path.startswith(prefix) or not path.endswith('.json'):
            continue
        login = path[len(prefix):-5]
        if login != ADMIN and (USERNAME.fullmatch(login) or TELEGRAM.fullmatch(login)):
            users.add(login)
    return sorted(users)


def heartbeat(store, identity, body):
    tab, sequence, visible = body.get('tab'), body.get('sequence'), body.get('visible')
    if identity.admin or body.get('login') != identity.login:
        raise AccountError(403, 'Hisob o‘zgardi. Sahifani yangilang.')
    if (not isinstance(tab, str) or not TAB.fullmatch(tab) or type(sequence) is not int
            or not 0 < sequence <= 2**31 or type(visible) is not bool):
        raise AccountError(400, 'Faollik ma’lumotlari noto‘g‘ri.')
    stamp = int(time.time())

    def merge(state):
        entry = state.setdefault(identity.login, {})
        pages = entry.get('pages', {})
        prior = pages.get(tab)
        # Do not let a delayed heartbeat overwrite a newer tab-close event.
        if prior and (sequence <= prior[0] or
                      (prior[2] == visible and stamp - prior[1] < 10)):
            return False, None
        for key, row in list(state.items()):
            if row.get('pages') and row.get('seen', 0) + 2 * TTL < stamp:
                row.pop('pages', None)
        pages = {key: page for key, page in pages.items() if page[1] + 2 * TTL >= stamp}
        pages[tab] = [sequence, stamp, visible]
        entry['seen'] = max(stamp, entry.get('seen', 0))
        entry['pages'] = dict(sorted(pages.items(), key=lambda pair: pair[1][1])[-12:])
        return True, None

    update_record(store, data_path('presence.json'), dict, merge)


def statuses(store, *, directory=False):
    users = user_directory(store) if directory else None
    state, _ = store.read(data_path('presence.json'))
    now = int(time.time())
    rows = []
    for login, entry in (state or {}).items():
        if login == ADMIN:
            continue
        # For incremental polls include only recent changes. A full list is
        # fetched on tab entry and every minute, including older accounts.
        if not directory and entry['seen'] < now - 2 * TTL:
            continue
        active = any(visible and stamp + TTL > now
                     for _, stamp, visible in entry.get('pages', {}).values())
        rows.append({'login': login, 'seen': entry['seen'], 'online': active})
    return {'users': users, 'activity': rows, 'time': now, 'ttl': TTL}
