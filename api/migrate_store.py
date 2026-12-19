"""Daily authenticated recovery. No legacy writes or public data exports."""
import base64
import hashlib
import hmac
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cloud_store import BlobStore, SupabaseStore, StorageDenied, StorageError


def manifest(source):
    rows = {}
    for item in source.list_items(''):
        key = item['pathname']
        if key.startswith(('freeget/preview/', 'service/probe-', 'freeget/v1/sessions/',
                           'freeget/v1/rate/')) or key == 'freeget/v1/presence.json':
            continue
        if key in rows or not item.get('uploadedAt'):
            raise StorageError('Invalid listing.')
        rows[key] = (item['size'], item['uploadedAt'], item.get('etag'))
    if 'freeget/v1/wallet.json' not in rows or not any(k.startswith('freeget/v1/users/') for k in rows):
        raise StorageError('Incomplete source.')
    return rows


def migrate(db, source, deadline):
    if db.rpc('status')['active']:
        return 'active'
    files = manifest(source)
    staged = db.rpc('scan')
    if staged.keys() - files.keys():
        raise StorageError('Unexpected staged files.')

    def copy(key):
        if time.monotonic() > deadline:
            return None
        raw, tag = source.read_bytes(key)
        size, _, etag = files[key]
        if raw is None or len(raw) != size or (etag and etag.strip('"') != tag.strip('"')):
            raise StorageError('Source changed.')
        if key == 'freeget/v1/wallet.json':
            state = json.loads(raw)
            if not all(isinstance(state.get(n), dict) for n in ('settings','wallets','topups')):
                raise StorageError('Invalid wallet.')
        if key.startswith('freeget/v1/users/'):
            user = json.loads(raw)
            if not user.get('epoch') or not (user.get('telegram') or user.get('password')):
                raise StorageError('Invalid account.')
        digest = hashlib.sha256(raw).hexdigest()
        if key not in staged:
            db.rpc('stage', key, base64.b64encode(raw).decode('ascii'), digest)
        elif digest != staged[key]:
            raise StorageError('Changed record.')
        return digest

    # Finish outstanding copies first on a resumed job, then verify the full source.
    # Check the wallet before starting parallel reads while Blob may be suspended.
    wallet = 'freeget/v1/wallet.json'
    wallet_digest = copy(wallet)
    if not wallet_digest:
        return 'partial'
    keys = sorted((key for key in files if key != wallet), key=lambda key: key in staged)
    with ThreadPoolExecutor(max_workers=5) as pool:
        verified = dict(zip(keys, pool.map(copy, keys)))
    verified[wallet] = wallet_digest
    if None in verified.values():
        return 'partial'
    if manifest(source) != files or db.rpc('scan') != verified:
        raise StorageError('Verification failed.')
    if not db.rpc('activate', payload=json.dumps(verified))['active']:
        raise StorageError('Activation failed.')
    return 'activated'


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        token = os.getenv('CRON_SECRET')
        if not token or not hmac.compare_digest(self.headers.get('Authorization','').encode(),
                                                ('Bearer ' + token).encode()):
            return self.send_error(403)
        try:
            status = migrate(SupabaseStore(), BlobStore(), time.monotonic() + 235)
        except StorageDenied:
            status = 'source_suspended'
        except Exception as exc:
            print('Store migration failed:', type(exc).__name__, flush=True)
            return self.send_error(503)
        print('Store migration:', status, flush=True)
        self.send_response(200)
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(status.encode())
