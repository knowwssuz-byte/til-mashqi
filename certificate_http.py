"""PDF delivery shared by the Vercel function and the local bot."""
import base64
import hashlib
import io
import os
import tempfile
import threading
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from cert_config import DEMO_KEY, FILENAME_PATTERN, KEY_PATTERN
from local_store import LocalCatalogStore

ROOT = Path(__file__).resolve().parent


class LocalArchive(LocalCatalogStore):
    def __init__(self, directory):
        self.directory = Path(directory)
        self.snapshots = self.directory / "v2"
        self.snapshots.mkdir(parents=True, exist_ok=True)
        self.init_catalog()

    def path(self, key):
        if not KEY_PATTERN.fullmatch(key):
            raise ValueError("Invalid certificate key.")
        return self.snapshots / (key + ".pdf")

    def read_pdf(self, key):
        path = self.path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError:
            pass
        try:
            return (self.directory / path.name).read_bytes()
        except FileNotFoundError:
            return None

    def publish_pdf(self, key, content):
        target = self.path(key)
        with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as part:
            temp = Path(part.name)
            try:
                part.write(content)
                part.flush()
                os.fsync(part.fileno())
                part.close()
                try:
                    os.link(temp, target)
                except FileExistsError:
                    return target.read_bytes()
                return content
            finally:
                temp.unlink(missing_ok=True)


def document_key(url):
    path = urlsplit(url)
    if path.path == "/api/certificate":
        values = parse_qs(path.query).get("key", [])
        candidate = values[0] if len(values) == 1 else ""
    elif path.path.startswith("/c/"):
        candidate = path.path[3:]
    else:
        candidate = ""
    return candidate if KEY_PATTERN.fullmatch(candidate) else None


def download_filename(document):
    try:
        metadata = PdfReader(io.BytesIO(document)).metadata or {}
        name = metadata.get("/CertificateFilename")
        if isinstance(name, str) and FILENAME_PATTERN.fullmatch(name):
            return name
    except (PdfReadError, ValueError, OSError, KeyError):
        pass
    return "Sertifikat.pdf"


class PdfHandler(BaseHTTPRequestHandler):
    def send_content(self, status, content_type, raw, *, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "private, no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Robots-Tag", "noindex, nofollow, noarchive")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in extra:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def error_message(self, status, text):
        self.send_content(status, "text/plain; charset=utf-8", text.encode("utf-8"))

    def serve(self):
        key = document_key(self.path)
        if not key:
            return self.error_message(404, "Sertifikat topilmadi. QR-kodni to‘liq skanerlang.")
        try:
            document = self.get_archive().read_pdf(key)
        except (OSError, RuntimeError, ValueError):
            return self.error_message(503, "PDFni hozir ochib bo‘lmadi. Qayta urinib ko‘ring.")
        if document is None:
            return self.error_message(404, "Bu havolada sertifikat topilmadi.")
        # Only the explicit export request renders a PNG. QR navigation always serves PDF.
        if self.headers.get('X-Practice-Image') == '1' and self.headers.get('Accept') == 'image/png':
            from report import page_image
            try:
                buf = io.BytesIO()
                page_image(document,1.55).save(buf,'PNG')
                return self.send_content(200,'image/png',buf.getvalue())
            except (RuntimeError,ValueError,OSError):
                return self.error_message(503,'PNG tayyorlanmadi.')
        digest = base64.b64encode(hashlib.sha256(document).digest()).decode("ascii")
        return self.send_content(200, "application/pdf", document, extra=[
            ("Content-Disposition", f'inline; filename="{download_filename(document)}"'),
            ("Content-Digest", f"sha-256=:{digest}:"),
        ])

    def do_GET(self):
        self.serve()

    def do_HEAD(self):
        self.serve()

    def log_message(self, fmt, *args):
        # The request URL carries the holder's document link.
        pass


def start_local_site(archive, origin, host, port, *, telegram_api=None):
    from admin_http import AdminRoutes

    class LocalHandler(AdminRoutes, PdfHandler):
        test_server = getattr(telegram_api,'test_server',False) is True

        def get_archive(self):
            return archive

        def site_origin(self):
            return origin

        def telegram_client(self):
            return nullcontext(telegram_api) if telegram_api is not None else super().telegram_client()

        def bot_identity(self):
            if telegram_api is not None:
                return telegram_api.bot_id
            return os.environ.get('BOT_TOKEN', '0:').split(':',1)[0]

        def serve(self):
            path = urlsplit(self.path).path
            if path in ('/admin','/admin.html','/namuna.pdf','/namuna.webp','/api/manage') or path.startswith('/s/'):
                return self.guarded_admin()
            assets = {'/':('index.html','text/html; charset=utf-8'),'/admin.js':('admin.js','text/javascript; charset=utf-8'),
                      '/studio.css':('studio.css','text/css; charset=utf-8'),'/site-font.woff':('site-font.woff','font/woff'),
                      '/robots.txt':('robots.txt','text/plain; charset=utf-8')}
            if path in assets:
                filename, kind = assets[path]
                return self.send_content(200, kind, (ROOT/'public'/filename).read_bytes())
            return super().serve()

        def do_POST(self):
            if urlsplit(self.path).path == '/api/manage':
                return self.guarded_admin()
            return self.error_message(404, 'Topilmadi.')

    if archive.read_pdf(DEMO_KEY) is None:
        # Keep the bundled demo's QR usable in the local archive as well.
        from report import demo_data, render
        from cert_config import pdf_url
        archive.publish_pdf(DEMO_KEY, render(demo_data(),None,pdf_url(origin,DEMO_KEY)))
    server = ThreadingHTTPServer((host, port), LocalHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
