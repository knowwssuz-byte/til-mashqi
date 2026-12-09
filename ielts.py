"""Freeget IELTS Academic practice results."""
import io
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from report import FIELD_FONT, SKILLS, add_qr, display_date, template_info


def overall(scores):
    return int(sum(scores) + 1) // 2 / 2


def estimated_level(score):
    for minimum, level in [(8.5, 'C2'), (7, 'C1'), (5.5, 'B2'), (4, 'B1')]:
        if score >= minimum:
            return level
    return 'Below B1'


def render_practice(form, url):
    template_info()
    output = io.BytesIO()
    page = Canvas(output, pagesize=(595, 842), invariant=1)
    page.setTitle('Freeget | IELTS Academic practice | NAMUNA')

    def label(x, y, value, size=12, color='#173047', width=490):
        page.setFillColor(color)
        size = min(size, width / max(1, stringWidth(value, FIELD_FONT, 1)))
        page.setFont(FIELD_FONT, size)
        page.drawString(x, y, value)

    page.setFillColor('#103b45')
    page.rect(0, 704, 595, 138, fill=1, stroke=0)
    label(42, 799, 'Freeget    /    NAMUNA', 14, '#9de6cf')
    label(42, 749, 'IELTS Academic practice', 29, 'white')
    label(42, 721, 'Unofficial score report', 13, 'white')
    label(42, 661, 'CANDIDATE', 10, '#097561')
    label(42, 630, form['last_name'], 19, width=375)
    label(42, 604, form['first_name'], 17, width=375)
    label(42, 581, form['patronymic'], 13, width=375)
    if form['photo']:
        page.drawImage(ImageReader(io.BytesIO(form['photo'])), 463, 554, 90, 116)
    label(42, 537, 'Test date    ' + display_date(form['issued']))
    label(42, 511, 'Candidate ID    ' + form['passport'])
    page.setFillColor('#e6f5ef')
    page.roundRect(42, 363, 511, 108, 12, fill=1, stroke=0)
    for index, (_, skill) in enumerate(SKILLS):
        x = 63 + index * 126
        label(x, 436, skill, 12)
        label(x, 388, format(form['scores'][index], '.1f'), 26)
    score = overall(form['scores'])
    label(42, 316, 'Overall band', 14)
    label(331, 316, 'Estimated CEFR', 14)
    label(42, 252, format(score, '.1f'), 46, '#097561')
    label(331, 252, estimated_level(score), 36)
    page.saveState()
    page.translate(105, 215)
    page.rotate(32)
    page.setFillAlpha(.14)
    label(0, 0, 'NAMUNA', 85, '#08755f')
    page.restoreState()
    add_qr(page, 842, url, (40, 650, 156, 766))
    label(175, 149, 'Scan for the Freeget practice copy', 13, width=370)
    label(175, 119, 'NAMUNA  /  For practice only', 12)
    label(42, 44, 'This practice report is not an official IELTS Test Report Form.', 10)
    page.save()
    return output.getvalue()
