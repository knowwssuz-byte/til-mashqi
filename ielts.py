"""Freeget IELTS Academic practice results."""
import io
import hashlib
from datetime import date, timedelta
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from report import ASSETS, FIELD_FONT, SKILLS, add_qr, display_date, template_info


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

    page.drawImage(str(ASSETS / 'ielts-layout.jpg'), 0, 0, 595, 842)
    label(16, 786, 'IELTS Academic', 29)
    label(427, 786, 'NAMUNA', 25, '#a32437')
    label(16, 758, 'Freeget   /   Practice Test Report', 15)
    label(16, 734, 'For practice only. This document is not an official IELTS result.', 10)
    details = form.get('details', {})
    def field(x, baseline, value, width):
        page.setFont('Helvetica', min(11, width / max(1, stringWidth(value, 'Helvetica', 1))))
        page.setFillColor('#141414')
        page.drawString(x, 842-baseline, value)

    field(108, 147, 'UZ004', 68)
    field(284, 147, display_date(form['issued']).replace('.', '/'), 68)
    number = int(hashlib.sha256(url.encode()).hexdigest()[:12], 16) % 1000000
    field(508, 147, f'S-{number:06d}', 65)
    field(108, 212, form['last_name'], 315)
    field(108, 250, (form['first_name']+' '+form['patronymic']).strip(), 315)
    field(108, 287, form['passport'], 175)
    if form['photo']:
        page.drawImage(ImageReader(io.BytesIO(form['photo'])), 467, 544, 96, 123)
    field(108, 334, details.get('birth', ''), 110)
    field(313, 334, details.get('sex', ''), 15)
    field(463, 334, 'Private Candidate', 110)
    field(108, 409, 'UZBEKISTAN', 455)
    field(108, 447, 'UZBEK', 455)
    score = overall(form['scores'])
    for x, value in zip([77,172,267,362,461], [*form['scores'], score]):
        field(x, 517, format(value,'.1f'), 21)
    field(551, 517, estimated_level(score), 26)
    label(17, 284, 'Practice comments', 10)
    label(28, 243, 'Freeget practice result', 13)
    label(28, 220, 'The CEFR level is an estimate.', 10)
    add_qr(page, 842, url, (365, 551, 463, 649))
    label(474, 247, 'Freeget PDF', 12)
    label(474, 226, 'Practice copy', 10)
    issue = date.fromisoformat(form['issued']) + timedelta(days=1)
    field(248, 721, issue.strftime('%d/%m/%Y'), 80)
    label(353, 124, 'Test Report ID', 10)
    field(442, 721, 'DEMO-' + url.split('/')[-1][:10], 126)
    page.saveState()
    page.translate(83, 368)
    page.rotate(24)
    page.setFillColor('#a32437')
    page.setFillAlpha(.22)
    page.setFont(FIELD_FONT, 83)
    page.drawString(0, 0, 'NAMUNA')
    page.restoreState()
    page.drawImage(str(ASSETS / 'partners.png'), 100, 32, 395, 69)
    label(16, 15, 'NAMUNA    •    Mashq natijasi. Rasmiy sertifikat sifatida amal qilmaydi.', 11)
    page.save()
    return output.getvalue()
