"""Use only the exercise fields of the saved specimens. Never import source PDF objects."""
import io
from datetime import date
from PIL import Image
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from report import ASSETS, FIELD_FONT, add_qr, page_image, practice_level, template_info
from ielts import estimated_level, overall

MARK = 'NAMUNA / RASMIY HUJJAT EMAS'


def specimen(form, url, base=None, personal=None):
    default, _, _ = template_info()
    band = form['exam'] == 'ielts'
    # Restrict imported artwork to field rows. Issuers, stamps, seals, signatures,
    # verification instructions, old QR codes and identifiers are not included.
    if band:
        with Image.open(ASSETS / 'ielts-layout.jpg') as original:
            art = original.convert('RGB')
        regions = [(165, 350), (463, 542)]
    else:
        art = page_image(base or default, 1.8).convert('RGB')
        regions = [(350, 635)]
    stream = io.BytesIO()
    c = Canvas(stream, pagesize=(595,842), invariant=1)
    c.setTitle(MARK)
    c.setAuthor('Sertifikatchi')
    accent = '#922D42' if band else '#944518'
    def rect(x,y,w,h,colour):
        c.setFillColor(colour)
        c.rect(x,842-y-h,w,h,stroke=0,fill=1)
    def text(x,y,value,size=12,limit=495,colour='#162C44'):
        value=str(value)
        c.setFont(FIELD_FONT,min(size,limit/max(.01,stringWidth(value,FIELD_FONT,1))))
        c.setFillColor(colour)
        c.drawString(x,842-y,value)
    def stripe(top):
        rect(0,top,595,49,accent)
        c.setFillColor('#FFFFFF')
        c.setFont('Helvetica-Bold',21)
        c.drawCentredString(297.5,842-top-32,MARK)
    stripe(0)
    stripe(793)
    text(34,85,'SERTIFIKATCHI   /   MASHQ NATIJALARI',12,480,accent)
    text(34,124,'IELTS Academic' if band else 'CEFR',28)
    issued=date.fromisoformat(form['issued']).strftime('%d.%m.%Y')
    text(365,123,'Mashq sanasi   '+issued,12,208)
    scores=form['scores']
    score=overall(scores) if band else int(sum(scores)/4+.5)
    level=estimated_level(score) if band else practice_level(score)
    if not band:
        rect(34,153,527,155,'#FFF4E7')
        text(55,190,'Ingliz tili  /  To‘rt ko‘nikma',16)
        text(55,248,f'{score} ball',34,240,accent)
        text(330,245,level,28,202,accent)
        text(55,283,'Taxminiy daraja  ·  0–75 ball',13)
    for top,bottom in regions:
        part=art.crop((0,round(top*art.height/842),art.width,round(bottom*art.height/842)))
        c.drawImage(ImageReader(part),0,842-bottom,595,bottom-top)
    if band:
        # Use the original skill grid; no declared nationality or test centre.
        text(25,398,'Mashq turi   /   Academic',13)
        text(25,434,'Ingliz tili  ·  to‘rt ko‘nikma',14)
        for x,value in zip([75,170,265,360,458],[*scores,score]):
            text(x,518,f'{value:.1f}',11,24)
        text(548,518,level,10,30)
        text(31,590,f'Overall band   {score:.1f}',21,400,accent)
        text(31,620,'Taxminiy daraja   '+level,13)
    else:
        text(174,503,'INGLIZ TILI',10,84)
        text(485,503,level,11,58)
        for (x,y),value in zip([(224,550),(344,550),(224,602),(344,602),(498,550)],[*scores,score]):
            text(x,y,value,11,28)
    if personal:
        for value,(x,y,w) in zip(personal['rows'],field_positions(band)):
            text(x,y,value,11,w)
        if personal['photo']:
            x,y,w,h=portrait_box(band)
            c.drawImage(ImageReader(io.BytesIO(personal['photo'])),x,842-y-h,w,h)
    c.saveState()
    c.setFillColor(accent)
    c.setFillAlpha(.15)
    c.translate(125,382)
    c.rotate(19)
    c.setFont('Helvetica-Bold',74)
    c.drawString(0,0,'NAMUNA')
    c.restoreState()
    text(34,690,'Faqat mustaqil mashq uchun',16,337,accent)
    text(34,721,'Bu natija til darajasini rasman tasdiqlamaydi.',11,350)
    text(34,754,'QR  /  '+('Ochiq PDF nusxasi' if personal else 'Ismsiz PDF nusxasi'),12,350)
    add_qr(c,842,url,(417,646,553,782))
    c.save()
    return stream.getvalue()


def field_positions(band):
    return ([(108,212,315),(108,250,315),(108,287,175),(108,334,110),(313,334,15)] if band
            else [(324,398,138),(216,416,245),(216,434,245),(216,452,245)])


def portrait_box(band):
    return (468,175,96,123) if band else (471,360,75,96)
