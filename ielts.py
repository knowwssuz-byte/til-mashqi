"""Freeget IELTS Academic practice results."""
import io
import hashlib
import re
import unicodedata
from datetime import date, timedelta
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from report import ASSETS, FIELD_FONT, template_info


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

    page.drawImage(str(ASSETS / 'ielts-layout.jpg'), 0, 0, 595, 842)
    page.setFillColor('#a32437')
    page.setFont(FIELD_FONT, 21)
    page.drawString(339, 795, 'NAMUNA')
    details = form.get('details', {})
    def field(x, baseline, value, width):
        page.setFont('Helvetica', min(11, width / max(1, stringWidth(value, 'Helvetica', 1))))
        page.setFillColor('#141414')
        page.drawString(x, 842-baseline, value)

    test_date = date.fromisoformat(form['issued'])
    field(284, 147, test_date.strftime('%d/%b/%Y').upper(), 76)
    number = int(hashlib.sha256(url.encode()).hexdigest()[:12], 16) % 1000000
    candidate_number = f'{number:06d}'
    field(508, 147, candidate_number, 65)
    field(108, 212, form['last_name'], 315)
    field(108, 250, (form['first_name']+' '+form['patronymic']).strip(), 315)
    field(108, 287, form['passport'], 175)
    if form['photo']:
        page.drawImage(ImageReader(io.BytesIO(form['photo'])), 468, 544, 96, 123)
    field(108, 334, details.get('birth', ''), 110)
    field(313, 334, details.get('sex', ''), 15)
    score = overall(form['scores'])
    for x, value in zip([77,172,267,362,461], [*form['scores'], score]):
        field(x, 517, format(value,'.1f'), 21)
    field(551, 517, estimated_level(score), 26)
    issue = test_date + timedelta(days=1)
    field(248, 721, issue.strftime('%d/%m/%Y'), 80)
    surname = unicodedata.normalize('NFKD', form['last_name']).upper()
    given_name = unicodedata.normalize('NFKD', form['first_name']).upper()
    surname_code = re.sub(r'[^A-Z]', '', surname)[:3].ljust(3, 'X')
    given_code = (re.sub(r'[^A-Z]', '', given_name) or 'X')[0]
    report_number = f'{test_date.year % 100:02d}UZ{candidate_number}{surname_code}{given_code}004A'
    field(442, 721, report_number, 126)
    page.saveState()
    page.translate(83, 368)
    page.rotate(24)
    page.setFillColor('#a32437')
    page.setFillAlpha(.22)
    page.setFont(FIELD_FONT, 83)
    page.drawString(0, 0, 'NAMUNA')
    page.restoreState()
    page.save()
    return output.getvalue()
