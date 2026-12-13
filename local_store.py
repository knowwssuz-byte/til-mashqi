"""Small transactional file catalog for the standalone polling version."""
import json
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from cloud_store import Conflict
from cert_config import EXPORT_PREFIX, LEGACY_PDF_PREFIX


class LocalCatalogStore:
    def init_catalog(self):
        self.catalog_db = self.directory/'catalog.sqlite3'
        with closing(sqlite3.connect(self.catalog_db)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS assets(path TEXT PRIMARY KEY, data BLOB NOT NULL, etag TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS visits(chat INTEGER PRIMARY KEY, updated TEXT NOT NULL)')

    def read_bytes(self, path):
        with closing(sqlite3.connect(self.catalog_db)) as db:
            row = db.execute('SELECT data,etag FROM assets WHERE path=?',(path,)).fetchone()
            return row or (None,None)

    def write_bytes(self, path, raw, mime, previous=None):
        etag = secrets.token_hex(12)
        with closing(sqlite3.connect(self.catalog_db,timeout=20)) as db, db:
            if previous is None:
                n = db.execute('INSERT OR IGNORE INTO assets VALUES (?,?,?)',(path,raw,etag)).rowcount
            else:
                n = db.execute('UPDATE assets SET data=?,etag=? WHERE path=? AND etag=?',(raw,etag,path,previous)).rowcount
            if not n: raise Conflict()
        return etag

    def read(self, path):
        raw, tag = self.read_bytes(path)
        return (json.loads(raw),tag) if raw is not None else (None,None)

    def put(self, path, value, previous=None):
        return self.write_bytes(path,json.dumps(value).encode(),'application/json',previous)

    def has_visit(self, chat):
        with closing(sqlite3.connect(self.catalog_db)) as db:
            return db.execute('SELECT 1 FROM visits WHERE chat=?',(chat,)).fetchone() is not None

    def visit(self, chat):
        with closing(sqlite3.connect(self.catalog_db,timeout=20)) as db, db:
            db.execute('INSERT OR REPLACE INTO visits VALUES (?,?)',(chat,datetime.now(timezone.utc).isoformat()))

    def list_items(self, prefix):
        if prefix.endswith('/users/'):
            with closing(sqlite3.connect(self.catalog_db)) as db:
                for path, in db.execute('SELECT path FROM assets WHERE path GLOB ?', (prefix+'*.json',)):
                    yield {'pathname':path}
        elif prefix == LEGACY_PDF_PREFIX:
            for pdf in self.directory.glob('*.pdf'):
                yield {'pathname':prefix+pdf.name,'uploadedAt':datetime.fromtimestamp(pdf.stat().st_mtime,timezone.utc).isoformat()}
        elif prefix == EXPORT_PREFIX:
            with closing(sqlite3.connect(self.catalog_db)) as db:
                for path, raw in db.execute('SELECT path,data FROM assets WHERE path GLOB ?', (prefix+'*.json',)):
                    yield {'pathname':path, 'uploadedAt':json.loads(raw)['at']}
        elif re.fullmatch(r'bot-[0-9]+/chats/',prefix):
            with closing(sqlite3.connect(self.catalog_db)) as db:
                for chat, updated in db.execute('SELECT chat,updated FROM visits'):
                    yield {'pathname':f'{prefix}{chat}.json','uploadedAt':updated}
