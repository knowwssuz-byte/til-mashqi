"""Private, versioned practice backgrounds. Never store raw admin uploads."""
import io
import secrets
import re
from pypdf import PdfReader, PdfWriter
from report import ASSETS, FIELD_FONT, template_info
from reportlab.pdfbase.pdfmetrics import stringWidth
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


def label_text(value):
    label = ' '.join(value.upper().split())
    if (len(label)>32 or not re.fullmatch(r"[A-Z0-9 .‘’ʻʼ'/–-]+", label)
            or label.count('NAMUNA') != 1 or not re.search(r"\bNAMUNA\b", label)):
        raise InvalidSample('Matnda NAMUNA so‘zi bir marta bo‘lsin. 32 tagacha lotin harfi, raqam yoki tinish belgisi kiriting.')
    return label


def draw_label(c, position, label, cefr_builtin=False):
    template_info()
    label = label_text(label)
    if position not in ('upper','middle','lower'):
        raise InvalidSample('NAMUNA joyini tanlang.')
    c.setFillColor('#ad1029')
    c.setFont(FIELD_FONT,min(12 if cefr_builtin else 17,220/stringWidth(label,FIELD_FONT,1)))
    c.drawCentredString(297,806 if cefr_builtin else 801,label)
    c.translate(297,dict(upper=550,middle=415,lower=308)[position])
    c.rotate(28)
    c.setFont('Helvetica-Bold',86)
    c.setFillAlpha(.48)
    c.drawCentredString(0,0,'NAMUNA')


def relabel(store, exam, expected, position, label):
    state,_ = current(store,exam)
    if state['revision'] != expected:
        raise Conflict()
    base = state.get('base',expected)
    raw = read_template(store,exam,base) or (ASSETS / (exam+'-sample.pdf')).read_bytes()
    writer = PdfWriter()
    page = writer.add_page(PdfReader(io.BytesIO(raw)).pages[0])
    content = page.get_contents()
    content.operations = [(args,op) for args,op in content.operations
                          if not (op==b'Tj' and ('NAMUNA' in str(args[0]) or str(args[0])=='Freeget practice copy'))]
    page.replace_contents(content)
    overlay = io.BytesIO()
    c = Canvas(overlay,pagesize=(595,842),invariant=1)
    draw_label(c,position,label,exam=='cefr' and base=='builtin')
    c.save()
    page.merge_page(PdfReader(overlay).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue(),base


def marked(raw, exam, position, label='NAMUNA'):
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
    draw_label(c,position,label)
    c.save()
    if len(buf.getvalue()) > 2900000:
        raise InvalidSample('PDF fonini soddalashtiring.')
    return buf.getvalue()


def activate(store, exam, expected, data, label='NAMUNA', position='middle', base=None):
    state, tag = current(store, exam)
    if state['revision'] != expected:
        raise Conflict()
    revision = secrets.token_hex(20) if data else 'builtin'
    if data:
        store.write_bytes(folder(exam)+revision+'.pdf',data,'application/pdf')
    state = dict(revision=revision, label=label_text(label), position=position)
    if base: state['base']=base
    store.put(folder(exam)+'active.json',state,tag)
    return state
