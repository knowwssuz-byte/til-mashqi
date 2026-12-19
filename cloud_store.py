"""Draft records and immutable PDF documents in private Supabase tables."""
import base64
import json
import os

import httpx

from cert_config import KEY_PATTERN, LEGACY_PDF_PREFIX, PDF_PREFIX


class Conflict(Exception):
    """A record was created or changed by a different invocation."""


class StorageError(RuntimeError):
    pass


class StorageDenied(StorageError):
    """The storage provider denied the server access."""


# Reuse TLS connections within a warm serverless process.
_HTTP = httpx.Client(timeout=httpx.Timeout(12, connect=5), follow_redirects=False,
                     limits=httpx.Limits(max_connections=20, max_keepalive_connections=10))


class PrivateStore:
    def read(self, key):
        raw, tag = self.read_bytes(key)
        return (json.loads(raw), tag) if raw is not None else (None, None)

    def put(self, key, value, previous=None):
        raw = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
        return self.write_bytes(key, raw, "application/json", previous)

    @staticmethod
    def pdf_path(key, prefix=PDF_PREFIX):
        if not KEY_PATTERN.fullmatch(key):
            raise ValueError("Invalid certificate key.")
        return f"{prefix}{key}.pdf"

    def read_pdf(self, key):
        raw, _ = self.read_bytes(self.pdf_path(key))
        if raw is None:
            raw, _ = self.read_bytes(self.pdf_path(key, LEGACY_PDF_PREFIX))
        if raw is not None and not raw.startswith(b"%PDF-"):
            raise StorageError("Invalid stored certificate.")
        return raw

    def publish_pdf(self, key, content):
        try:
            self.write_bytes(self.pdf_path(key), content, "application/pdf")
        except Conflict:
            # A previous attempt may already have stored the file before Telegram replied.
            stored = self.read_pdf(key)
            if stored is None:
                raise StorageError("Published certificate could not be read.")
            return stored
        return content

    def __init__(self):
        self.url = os.getenv('SERT_DB_URL', '').rstrip('/') + '/rest/v1/rpc/sert_store'
        self.headers = {'apikey': os.getenv('SERT_DB_KEY', ''),
                        'x-sert-token': os.getenv('SERT_DB_SECRET', '')}
        if not all(self.headers.values()) or not self.url.startswith('https://'):
            raise StorageError('Missing database configuration.')

    def rpc(self, op, key='', payload=None, prior=None):
        try:
            res = _HTTP.post(self.url, headers=self.headers,
                             json=dict(op=op, k=key, payload=payload, prior=prior),
                             timeout=httpx.Timeout(30, connect=6))
            if res.status_code in (401, 403):
                raise StorageDenied('Database access denied.')
            res.raise_for_status()
            result = res.json()
        except (httpx.HTTPError, ValueError):
            raise StorageError('Database operation failed.') from None
        if not isinstance(result, dict):
            raise StorageError('Bad database response.')
        if result.get('conflict'):
            raise Conflict()
        return result

    def read_bytes(self, key):
        row = self.rpc('read', key)
        if not row:
            return None, None
        return base64.b64decode(row['body']), row['version']

    def write_bytes(self, key, raw, content_type, previous=None):
        return self.rpc('write', key, base64.b64encode(raw).decode('ascii'), previous)['version']

    def delete_probe(self, key):
        if not key.startswith('service/probe-'):
            raise ValueError('Invalid probe.')
        self.rpc('delete', key)

    def list_items(self, prefix):
        cursor = None
        while True:
            rows = self.rpc('list', prefix, prior=cursor)['items']
            yield from rows
            if len(rows) < 500:
                break
            cursor = rows[-1]['pathname']
