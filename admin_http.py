"""Same-origin admin API and public sample delivery for Vercel and local polling."""
import json
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from accounts import AccountError, Accounts, same_origin
from cloud_store import Conflict, StorageError
from samples import BUILTIN, MAX_UPLOAD, VERSION, InvalidSample, SampleCatalog

ADMIN_PAGE = Path(__file__).resolve().parent / 'assets' / 'admin.html'


class AdminRoutes:
    test_server = False

    def json_result(self, status, obj, extra=()):
        self.send_content(status,'application/json; charset=utf-8',json.dumps(obj,ensure_ascii=False).encode(),extra=extra)

    def admin_error(self, status, message):
        return self.json_result(status,{'error':message})

    def public_sample(self, kind, version=None):
        catalog = SampleCatalog(self.get_archive(), self.site_origin())
        if kind not in ('pdf','cover') or (version not in (None,BUILTIN) and not VERSION.fullmatch(version)):
            return self.error_message(404,'Namuna topilmadi.')
        try:
            asset = 'show.pdf' if kind == 'pdf' else 'cover.webp'
            raw = catalog.current_example(asset) if version is None else catalog.asset(version,asset)
        except FileNotFoundError:
            return self.error_message(404,'Namuna topilmadi.')
        if kind == 'cover':
            return self.send_content(200,'image/webp',raw)
        return self.send_content(200,'application/pdf',raw,extra=[('Content-Disposition','inline; filename="CEFR_namuna.pdf"')])

    def serve_admin(self):
        path = urlsplit(self.path)
        query = parse_qs(path.query)
        val = lambda name, default='': query.get(name,[default])[0]
        get = self.command in ('GET','HEAD')
        if get:
            if path.path in ('/namuna.pdf','/namuna.webp') or val('asset'):
                return self.public_sample(val('asset') or ('pdf' if path.path.endswith('.pdf') else 'cover'),val('v') or None)
            if path.path.startswith('/s/'):
                return self.public_sample('pdf',path.path[3:])
        op = val('op','info')
        store = self.get_archive()
        auth = Accounts(store)
        if get and (op == 'page' or path.path in ('/admin', '/admin.html')):
            identity = auth.current(self)
            if not identity or not identity.admin:
                return self.send_content(303, 'text/plain; charset=utf-8', b'', extra=[('Location', '/')])
            return self.send_content(200, 'text/html; charset=utf-8', ADMIN_PAGE.read_bytes())
        if not get and not same_origin(self, 'X-Admin-Request'):
            return self.admin_error(403, 'Sahifani yangilab, yana urinib ko‘ring.')
        auth.require(self, admin=True)
        catalog = SampleCatalog(store,self.site_origin())
        if op.startswith('exercise-'):
            import exercise_templates as templates
            from practice_sample import specimen
            from report import page_image
            import io
            exam = val('exam')
            if get and op == 'exercise-info':
                return self.json_result(200,templates.current(store,exam)[0])
            if not get and op in ('exercise-preview','exercise-save','exercise-reset'):
                expected = self.headers.get('X-Revision','')
                if op == 'exercise-reset':
                    return self.json_result(200,templates.activate(store,exam,expected,None))
                label = templates.label_text(val('label','NAMUNA'))
                position = val('position')
                base = None
                if val('reuse') == '1':
                    data,base = templates.relabel(store,exam,expected,position,label)
                else:
                    raw = self.read_body(MAX_UPLOAD)
                    if raw is None: return
                    data = templates.marked(raw,exam,position,label)
                if op == 'exercise-preview':
                    form = dict(exam=exam,issued='2026-01-01',scores=[7 if exam=='ielts' else 60]*4)
                    pdf = specimen(form,'https://example.invalid/',dict(rows=['TEST']*4,photo=None),data)
                    buf = io.BytesIO()
                    page_image(pdf,1.5).save(buf,'WEBP',quality=90)
                    return self.send_content(200,'image/webp',buf.getvalue())
                return self.json_result(200,templates.activate(store,exam,expected,data,label,position,base))
        if get and op == 'info':
            return self.json_result(200,catalog.current()[0])
        if not get and op in ('preview','publish'):
            mode = val('mode')
            if mode not in ('sample','blank') or self.headers.get_content_type() != 'application/pdf':
                return self.admin_error(415,'PDF fayl va foydalanish turini tanlang.')
            raw = self.read_body(MAX_UPLOAD)
            if raw is None: return
            if mode == 'sample':
                from exercise_templates import marked
                raw = marked(raw,'cefr',val('position','middle'),val('label','NAMUNA'))
            candidate = catalog.prepare(raw, mode)
            if op == 'preview':
                return self.send_content(200,'image/webp',candidate[3])
            state = catalog.publish(candidate,mode,unquote(self.headers.get('X-File-Name','CEFR.pdf')),
                                    self.headers.get('X-Revision',''))
            return self.json_result(200,state)
        return self.admin_error(404,'Amal topilmadi.')

    def read_body(self, limit):
        try:
            length = int(self.headers.get('Content-Length','0'))
        except ValueError:
            length = 0
        if not 0 < length <= limit:
            self.admin_error(413,'Fayl hajmi 4 MB gacha bo‘lishi kerak.' if limit == MAX_UPLOAD else 'So‘rov hajmi noto‘g‘ri.')
            return None
        data = self.rfile.read(length)
        if len(data) != length:
            self.admin_error(400,'Yuklash tugallanmadi. Qayta urinib ko‘ring.')
            return None
        return data

    def guarded_admin(self):
        try:
            return self.serve_admin()
        except AccountError as exc:
            return self.admin_error(exc.status, str(exc))
        except InvalidSample as exc:
            return self.admin_error(422,str(exc))
        except Conflict:
            return self.admin_error(409,'Ma’lumot boshqa oynada yangilangan. Ro‘yxatni yangilab, yana urining.')
        except (StorageError,OSError,RuntimeError,ValueError,KeyError) as exc:
            print('Admin request:',type(exc).__name__,flush=True)
            return self.admin_error(503,'Aloqa vaqtincha uzildi. Ro‘yxatni yangilang va kerak bo‘lsa amalni takrorlang.')
