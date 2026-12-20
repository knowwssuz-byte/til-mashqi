"""Private, versioned practice backgrounds. Never store raw admin uploads."""
import io
import secrets
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from samples import InvalidSample, VERSION, prepare_page
from report import page_image
from cloud_store import Conflict, StorageError


def folder(exam):
    if exam not in ('ielts', 'cefr'):
        raise InvalidSample('Imtihonni tanlang.')
    return 'cefr/samples/practice/' + exam + '/'


def current(store, exam):
    state, tag = store.read(folder(exam)+'active.json')
    return state or {'revision':'builtin'}, tag


def read_template(store, exam, version):
    if version == 'builtin':
        return None
    if not VERSION.fullmatch(version):
        raise StorageError('Unknown sample')
    raw, _ = store.read_bytes(folder(exam)+version+'.pdf')
    if not raw:
        raise StorageError('Missing sample')
    return raw


def marked(raw, exam, position):
    folder(exam)
    if position not in ('upper','middle','lower'):
        raise InvalidSample('NAMUNA joyini tanlang.')
    prepare_page(raw, 'sample')
    # Flatten only the first, validated A4 page. Discard actions and metadata.
    image = page_image(raw, 2.5).convert('RGB')
    jpeg = io.BytesIO()
    image.save(jpeg, 'JPEG', quality=90, optimize=True)
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(595,842), invariant=1)
    c.drawImage(ImageReader(jpeg),0,0,595,842)
    c.setFont('Helvetica-Bold',17)
    c.setFillColor('#ad1029')
    c.drawCentredString(297,801,'NAMUNA')
    c.translate(297,dict(upper=550,middle=415,lower=308)[position])
    c.rotate(28)
    c.setFont('Helvetica-Bold',86)
    c.setFillAlpha(.48)
    c.drawCentredString(0,0,'NAMUNA')
    c.save()
    if len(buf.getvalue()) > 2900000:
        raise InvalidSample('PDF fonini soddalashtiring.')
    return buf.getvalue()


def activate(store, exam, expected, data):
    state, tag = current(store, exam)
    if state['revision'] != expected:
        raise Conflict()
    revision = secrets.token_hex(20) if data else 'builtin'
    if data:
        store.write_bytes(folder(exam)+revision+'.pdf',data,'application/pdf')
    state = {'revision':revision}
    store.put(folder(exam)+'active.json',state,tag)
    return state
