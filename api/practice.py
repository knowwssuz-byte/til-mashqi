"""Generate a clearly marked practice report without storing personal input."""
import io
import json
import sys
import unicodedata
from pathlib import Path
from functools import lru_cache
from http.server import BaseHTTPRequestHandler

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from report import mean_score, practice_level, FIELD_FONT_PATH, FIELD_FONT


@lru_cache(maxsize=1)
def register_font():
    pdfmetrics.registerFont(TTFont(FIELD_FONT, str(FIELD_FONT_PATH)))


def normalize(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get('name'), str):
        raise ValueError('Ism va familiyani kiriting.')
    name = ' '.join(unicodedata.normalize('NFC', payload['name']).split())
    if not 1 <= len(name) <= 70 or not any(c.isalpha() for c in name) or any(
        not (c.isalpha() or unicodedata.category(c).startswith('M') or c in " .-’‘ʻʼ'") for c in name
    ):
        raise ValueError('Ism va familiyani harflarda yozing.')
    scores = payload.get('scores')
    if not isinstance(scores, list) or len(scores) != 4 or any(type(x) is not int or not 0 <= x <= 75 for x in scores):
        raise ValueError('To‘rtta butun ballni 0 dan 75 gacha kiriting.')
    return name, scores


def practice_pdf(name, scores):
    register_font()
    out = io.BytesIO()
    pdf = canvas.Canvas(out, pagesize=A4, pageCompression=1)
    width, height = A4
    pdf.setTitle('Til mashqi · CEFR natija varaqasi')
    ink, teal, mint = map(HexColor, ('#152b28', '#007467', '#e8f5ef'))
    pdf.setFillColor(ink)
    pdf.rect(0, height - 160, width, 160, fill=1, stroke=0)
    pdf.setFillColor(HexColor('#ffffff'))
    pdf.setFont(FIELD_FONT, 13)
    pdf.drawString(45, height-54, 'TIL MASHQI   /   CEFR PRACTICE')
    pdf.setFont(FIELD_FONT, 29)
    pdf.drawString(45, height-106, 'Natija varaqasi')
    pdf.setFont(FIELD_FONT, 12)
    pdf.drawRightString(width-45, height-105, 'NAMUNA')
    pdf.setFillColor(ink)
    pdf.setFont(FIELD_FONT, 11)
    pdf.drawString(45, height-200, 'ISHTIROKCHI')
    size = 18
    while pdf.stringWidth(name, FIELD_FONT, size) > width - 90:
        size -= 1
    pdf.setFont(FIELD_FONT, size)
    pdf.drawString(45, height-229, name)
    for index, (label, score) in enumerate(zip(('Listening', 'Reading', 'Writing', 'Speaking'), scores)):
        y = height - 300 - index * 56
        pdf.setFillColor(ink)
        pdf.setFont(FIELD_FONT, 13)
        pdf.drawString(45, y, label)
        pdf.drawRightString(width-45, y, f'{score} / 75')
        pdf.setFillColor(mint)
        pdf.rect(45, y-15, width-90, 5, fill=1, stroke=0)
        pdf.setFillColor(teal)
        pdf.rect(45, y-15, (width-90)*score/75, 5, fill=1, stroke=0)
    overall = mean_score(scores)
    pdf.setFillColor(mint)
    pdf.roundRect(45, 215, width-90, 103, 12, fill=1, stroke=0)
    pdf.setFillColor(ink)
    pdf.setFont(FIELD_FONT, 12)
    pdf.drawString(62, 285, 'O‘RTACHA BALL')
    pdf.drawRightString(width-62, 285, 'TAXMINIY DARAJA')
    pdf.setFont(FIELD_FONT, 26)
    pdf.drawString(62, 242, f'{overall} / 75')
    pdf.drawRightString(width-62, 242, practice_level(overall))
    pdf.setFont(FIELD_FONT, 11)
    pdf.drawString(45, 155, 'Mashq natijasi. Rasmiy sertifikat sifatida ishlatilmaydi.')
    pdf.showPage()
    pdf.save()
    return out.getvalue()


class handler(BaseHTTPRequestHandler):
    def send_data(self, status, content_type, body):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        if status == 200:
            self.send_header('Content-Disposition', 'attachment; filename="CEFR-mashq-natijasi.pdf"')
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 4096 or self.headers.get_content_type() != 'application/json':
                raise ValueError('Forma ma’lumotlarini tekshiring.')
            name, scores = normalize(json.loads(self.rfile.read(size)))
        except (ValueError, UnicodeError) as err:
            message = 'Forma ma’lumotlarini tekshiring.' if isinstance(err, (json.JSONDecodeError, UnicodeError)) else str(err)
            return self.send_data(400, 'application/json', json.dumps({'error':message}).encode())
        return self.send_data(200, 'application/pdf', practice_pdf(name, scores))
