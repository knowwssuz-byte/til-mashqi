"""Aggregate metadata only, using Tashkent calendar days for reports."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import re

from cert_config import DEMO_KEY, EXPORT_PREFIX, KEY_PATTERN, LEGACY_PDF_PREFIX
from cloud_store import Conflict

TASHKENT = timezone(timedelta(hours=5))
# Demonstration PDFs persisted by the original three releases share the user PDF prefix.
OLD_SAMPLES = {DEMO_KEY, 'QC7nyVyZH4cbgk17as3uZDFirbW2T9Ep',
               'p-RzRMSylaLzspK-cdC_0nmj83cTLw5r','qoaDn9yaEiyOh_HxiEVSxg3zQ15Opx42'}


def record_export(store, key):
    try:
        store.put(f'{EXPORT_PREFIX}{key}.json', {'at':datetime.now(timezone.utc).isoformat()})
    except Conflict:
        pass  # The same immutable PDF may be requested again after a retry.


def day_for(record):
    stamp = datetime.fromisoformat(record['uploadedAt'].replace('Z','+00:00'))
    return stamp.astimezone(TASHKENT).date()


def summarize(store, bot_id, days):
    today = datetime.now(TASHKENT).date()
    first = today - timedelta(days=days-1)
    chat_prefix = f'bot-{bot_id}/chats/'

    def chats():
        total, active = 0, 0
        for row in store.list_items(chat_prefix):
            if not re.fullmatch(r'[0-9]+\.json',row['pathname'][len(chat_prefix):]):
                continue
            total += 1
            if first <= day_for(row) <= today:
                active += 1
        return total, active

    def documents():
        count, by_day = 0, Counter()
        for prefix, suffix in ((LEGACY_PDF_PREFIX, '.pdf'), (EXPORT_PREFIX, '.json')):
            for row in store.list_items(prefix):
                name = row['pathname'][len(prefix):]
                key = name.removesuffix(suffix)
                if not name.endswith(suffix) or not KEY_PATTERN.fullmatch(key) or key in OLD_SAMPLES:
                    continue
                count += 1
                day = day_for(row)
                if first <= day <= today:
                    by_day[day] += 1
        return count, by_day

    with ThreadPoolExecutor(max_workers=2) as pool:
        users = pool.submit(chats)
        documents_total, timeline = documents()
        users_total, active = users.result()
    daily = [{'date':(first+timedelta(days=i)).isoformat(),'count':timeline[first+timedelta(days=i)]} for i in range(days)]
    return dict(users=users_total, active=active, pdfs=documents_total, period_pdfs=sum(timeline.values()),
                daily=daily, at=datetime.now(TASHKENT).isoformat(timespec='seconds'))
