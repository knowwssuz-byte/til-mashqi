"""Publish a CEFR example atomically and pin the background used by each draft."""
import hashlib
import io
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

import pypdfium2 as pdfium
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from cloud_store import Conflict
from report import ASSETS, _pdfium_lock, demo_data, page_image, render
from template_page import prepare_template

BUILTIN = 'builtin'
EXAMPLE_FORMAT = 4
POINTER = 'cefr/samples/v1/active.json'
MAX_UPLOAD = 4_000_000
VERSION = re.compile(r'[a-f0-9]{40}\Z')
DEFAULT = dict(revision=BUILTIN, sample=BUILTIN, template=BUILTIN, name='CEFR namunasi',
               mode='blank', updated=None)


class InvalidSample(ValueError):
    pass


def path_for(version, kind, schema=2):
    if not VERSION.fullmatch(version) or kind not in ('base.pdf', 'show.pdf', 'cover.webp'):
        raise ValueError('Invalid sample path')
    return f'cefr/samples/v{schema}/{version}/{kind}'


def prepare_page(raw, mode):
    if mode not in ('sample', 'blank') or not 0 < len(raw) <= MAX_UPLOAD or not raw.startswith(b'%PDF-'):
        raise InvalidSample('4 MB gacha bo‘lgan PDF faylni tanlang.')
    try:
        with _pdfium_lock, pdfium.PdfDocument(raw) as doc:
            if len(doc) != 1:
                raise InvalidSample('Namuna bitta sahifadan iborat bo‘lishi kerak.')
            w, h = doc.get_page_size(0)
        if not (abs(w - 595.28) <= 6 and abs(h - 841.89) <= 7):
            raise InvalidSample('PDF sahifasi tik A4 o‘lchamida bo‘lishi kerak.')
        if mode == 'blank':
            return prepare_template(raw)
        # A ready example keeps selectable type and ordinary PDF links. Only
        # passive single-page documents may be served unchanged on this origin.
        reader = PdfReader(io.BytesIO(raw), strict=False)
        if reader.is_encrypted:
            raise InvalidSample('Parolsiz PDF yuklang.')
        root, page = reader.root_object, reader.pages[0]
        names = root.get('/Names', {})
        if hasattr(names, 'get_object'):
            names = names.get_object()
        passive = not (any(key in root for key in ('/AA','/OpenAction','/AcroForm','/Collection','/AF','/Outlines')) or
                       any(key in names for key in ('/JavaScript','/EmbeddedFiles')) or '/AA' in page or '/AF' in page)
        for ref in page.get('/Annots', []):
            ann = ref.get_object()
            act = ann.get('/A', {})
            if hasattr(act, 'get_object'):
                act = act.get_object()
            if (ann.get('/Subtype') != '/Link' or '/AA' in ann or '/Next' in act or
                (act and (act.get('/S') != '/URI' or not str(act.get('/URI','')).lower().startswith(('https://','http://'))))):
                passive = False
                break
        if passive:
            return raw
        # Flatten an interactive or active display-only example before publishing it.
        pic = page_image(raw, 2.4, forms=True)
        compressed = io.BytesIO()
        for quality in (94, 84, 72):
            compressed.seek(0)
            compressed.truncate()
            pic.save(compressed, format='JPEG', quality=quality, subsampling=1, optimize=True)
            if compressed.tell() <= 2_450_000:
                break
        out = io.BytesIO()
        c = Canvas(out, pagesize=(595.28, 841.89), pageCompression=1, invariant=1)
        c.drawImage(ImageReader(io.BytesIO(compressed.getvalue())), 0, 0, 595.28, 841.89)
        c.showPage()
        c.save()
        return out.getvalue()
    except InvalidSample:
        raise
    except Exception as exc:
        raise InvalidSample('PDF ochilmadi. Faylni parolsiz PDF sifatida qayta saqlang.') from exc


class SampleCatalog:
    def __init__(self, store, origin):
        self.store, self.origin = store, origin.rstrip('/')

    def current(self):
        state, tag = self.store.read(POINTER)
        return state or DEFAULT.copy(), tag

    def current_example(self, kind):
        current, _ = self.current()
        version = current['sample']
        if version == BUILTIN or current['mode'] != 'blank' or current.get('example_format') == EXAMPLE_FORMAT:
            return self.asset(version, kind)
        # Refresh the demo derived from an existing admin template under its
        # own URL. Previously shared sample URLs still serve their original bytes.
        version = hashlib.sha256(f"cefr/example/v{EXAMPLE_FORMAT}/{current['template']}".encode()).hexdigest()[:40]
        raw, _ = self.store.read_bytes(path_for(version, kind))
        if raw is None:
            base = self.asset(current['template'], 'base.pdf')
            sample, cover = self.display_assets(version, base, 'blank')
            files = {'show.pdf': sample, 'cover.webp': cover}
            self.save_assets(version, files)
            raw = files[kind]
        return raw

    def asset(self, version, kind):
        if version == BUILTIN:
            if kind == 'base.pdf':
                return None  # report.render uses its bundled background by default.
            return (ASSETS / {'show.pdf': 'showcase.pdf', 'cover.webp': 'showcase.webp'}[kind]).read_bytes()
        raw, _ = self.store.read_bytes(path_for(version, kind))
        if raw is not None:
            return raw
        # Existing drafts include their original version ID. Derive corrected
        # assets alongside v1 files without changing any published personal PDF.
        legacy_base, _ = self.store.read_bytes(path_for(version, 'base.pdf', schema=1))
        if legacy_base is not None:
            base = prepare_template(legacy_base, legacy=True)
            show, cover = self.display_assets(version, base, 'blank')
            files = {'base.pdf':base, 'show.pdf':show, 'cover.webp':cover}
            self.save_assets(version, files)
            return files[kind]
        raw, _ = self.store.read_bytes(path_for(version, kind, schema=1))
        if raw is None:
            raise FileNotFoundError('Sample not found.')
        return raw

    def display_assets(self, version, page, mode):
        sample = render(demo_data(), None, f'{self.origin}/s/{version}', base=page) if mode == 'blank' else page
        image = io.BytesIO()
        try:
            page_image(sample, 1.4).save(image, 'WEBP', quality=89, method=4)
        except Exception as exc:
            raise InvalidSample('PDF tasvirini ochib bo‘lmadi. Faylni qayta saqlab yuklang.') from exc
        return sample, image.getvalue()

    def prepare(self, raw, mode):
        page = prepare_page(raw, mode)
        prefix = f'cefr/v{EXAMPLE_FORMAT}/'.encode() if mode == 'blank' else b'cefr/v2/'
        version = hashlib.sha256(prefix + mode.encode('ascii') + b'\0' + raw).hexdigest()[:40]
        sample, cover = self.display_assets(version, page, mode)
        return version, page, sample, cover

    def save_assets(self, version, files):
        for kind, data in files.items():
            mime = 'image/webp' if kind == 'cover.webp' else 'application/pdf'
            try:
                self.store.write_bytes(path_for(version, kind), data, mime)
            except Conflict:
                pass  # Immutable derivatives are shared by concurrent requests/retries.

    def publish(self, prepared, mode, name, expected_revision):
        current, etag = self.current()
        version, page, sample, cover = prepared
        if current['sample'] == version and current['mode'] == mode:
            return current
        if current['revision'] != expected_revision:
            raise Conflict()
        files = {'show.pdf':sample, 'cover.webp':cover}
        if mode == 'blank':
            files['base.pdf'] = page
        self.save_assets(version, files)
        name = Path(name.replace('\\', '/')).name
        name = ''.join(c for c in name if c.isprintable())[:100].strip() or 'CEFR.pdf'
        entry = dict(sample=version, template=version if mode == 'blank' else current['template'],
                     revision=secrets.token_hex(12), name=name, mode=mode, example_format=EXAMPLE_FORMAT,
                     updated=datetime.now(timezone.utc).isoformat(timespec='seconds'))
        self.store.put(POINTER, entry, etag)
        return entry
