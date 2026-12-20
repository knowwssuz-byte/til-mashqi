"""Fill the marked, anonymized copies only."""
from pypdf import PdfReader, PdfWriter, Transformation
from report import display_date, expiration_date
import io
import hashlib
from datetime import date

from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from report import ASSETS, FIELD_FONT, add_qr, practice_level, template_info
from ielts import estimated_level, overall

MARK = 'NAMUNA / RASMIY HUJJAT EMAS'



def specimen(form, url, personal=None, background=None, order_key=None):
    template_info()
    band = form['exam'] == 'ielts'
    source = PdfReader(io.BytesIO(background)) if background else PdfReader(ASSETS / ('ielts-sample.pdf' if band else 'cefr-sample.pdf'))
    writer = PdfWriter()
    page = writer.add_page(source.pages[0])
    if page.extract_text().count('NAMUNA') != (2 if band or background else 1):
        raise ValueError('Namuna belgisi topilmadi.')
    if band and not background:
        content = page.get_contents()
        content.operations = [(args,op) for args,op in content.operations
                              if not (op == b'Tj' and str(args[0]) == 'Freeget practice copy')]
        page.replace_contents(content)
    token = hashlib.sha256((order_key or url).encode()).hexdigest().upper()
    height = float(page.mediabox.height)
    stream = io.BytesIO()
    c = Canvas(stream, pagesize=(float(page.mediabox.width), height), invariant=1)

    def text(x,y,value,limit=100):
        value = str(value)
        font = 'Helvetica' if band and value.isascii() else FIELD_FONT
        c.setFont(font,min(11 if band else 9,limit/max(.01,stringWidth(value,font,1))))
        c.setFillColor('#141414')
        c.drawString(x,height-y,value)

    issued = form['issued']
    scores = form['scores']
    if band:
        day = date.fromisoformat(issued)
        text(284,147,day.strftime('%d/%b/%Y').upper(),70)
        text(506,147,'S-DEMO-'+token[:6],70)
        text(248,721,day.strftime('%d/%m/%Y'))
        text(442,721,'DEMO-'+token[6:18],123)
        score = overall(scores)
        for x,value in zip([77,172,267,362,461],[*scores,score]):
            text(x,517,f'{value:.1f}',24)
        text(551,517,estimated_level(score),24)
    else:
        score = int(sum(scores)/4+.5)
        text(352.5,340.69,'DEMO')
        text(502.5,503.49,practice_level(score),38)
        for (x,y),value in zip([(225,550),(345,550),(226.5,602),(345,603.5),(498.75,550.85)],[*scores,score]):
            text(x,y,value,28)
        text(150,665.13,display_date(issued))
        text(450,664.32,display_date(expiration_date(issued)))
    if personal:
        for value,(x,y,w) in zip(personal['rows'],field_positions(band)):
            text(x,y,value.upper(),w)
        if personal['photo']:
            x,y,w,h=portrait_box(band)
            c.drawImage(ImageReader(io.BytesIO(personal['photo'])),x,height-y-h,w,h)
    add_qr(c,height,url,(238,566,324,652) if band else (225,674,325,774))
    c.save()
    page.merge_page(PdfReader(stream).pages[0])
    # Reserve the bottom 6% on generated copies only. Match compose() in personal.js.
    width = float(page.mediabox.width)
    page.add_transformation(Transformation().scale(.94).translate(width*.03,height*.06))
    footer = io.BytesIO()
    strip = Canvas(footer,pagesize=(width,height),invariant=1)
    strip.setFillColor('#852238')
    strip.rect(width*.03,4,width*.94,height*.06-8,stroke=0,fill=1)
    strip.setFillColor('#FFFFFF')
    strip.setFont('Helvetica-Bold',21)
    strip.drawCentredString(width/2,height*.03-7,MARK)
    strip.save()
    page.merge_page(PdfReader(footer).pages[0])
    writer.add_metadata({'/Title': MARK, '/PracticeFooter': 'v1'})
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def field_positions(band):
    return ([(108,212,315),(108,250,315),(108,287,175),(108,334,110),(313,334,15)] if band
            else [(330,397.75,132),(225,415.8,237),(225,433.86,237),(225,452.66,237)])


def portrait_box(band):
    return (468,175,96,123) if band else (471,360.277,75,96.465)
