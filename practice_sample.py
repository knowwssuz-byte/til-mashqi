```python
"""Fill the marked, anonymized copies only."""
from pypdf import PdfReader, PdfWriter
from report import display_date, expiration_date
import io
import hashlib
from base64 import b32encode
from datetime import date

from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from report import ASSETS, FIELD_FONT, add_qr, practice_level, template_info
from ielts import estimated_level, overall

MARK = 'NAMUNA'


def specimen(form, url, personal=None, background=None, order_key=None):
    template_info()
    band = form['exam'] == 'ielts'

    source = PdfReader(io.BytesIO(background)) if background else PdfReader(
        ASSETS / ('ielts-sample.pdf' if band else 'cefr-sample.pdf')
    )

    writer = PdfWriter()
    page = writer.add_page(source.pages[0])

    # Replace the built-in repetitive legend with a conspicuous exercise mark.
    # Custom admin labels remain intact and original files are never rewritten.
    if not background:
        content = page.get_contents()
        content.operations = [
            (args, op)
            for args, op in content.operations
            if not (
                op == b'Tj'
                and str(args[0]) in ('Freeget practice copy', 'NAMUNA')
            )
        ]
        page.replace_contents(content)

    token = hashlib.sha256((order_key or url).encode()).hexdigest().upper()
    height = float(page.mediabox.height)

    stream = io.BytesIO()
    c = Canvas(
        stream,
        pagesize=(float(page.mediabox.width), height),
        invariant=1
    )

    if not background:
        c.saveState()
        c.translate(
            float(page.mediabox.width) / 2,
            height * (.54 if band else .49)
        )
        c.rotate(28)
        c.setFont('Helvetica-Bold', 51)
        c.setFillColor('#454E5B')
        c.setFillAlpha(.43)
        c.drawCentredString(0, 0, 'namuna')
        c.restoreState()

    def text(x, y, value, limit=100, colour='#141414'):
        value = str(value)
        font = 'Helvetica' if band and value.isascii() else FIELD_FONT

        c.setFont(
            font,
            min(11 if band else 9, limit / max(.01, stringWidth(value, font, 1)))
        )
        c.setFillColor(colour)
        c.drawString(x, height - y, value)

    issued = form['issued']
    scores = form['scores']

    if band:
        day = date.fromisoformat(issued)

        text(284, 147, day.strftime('%d/%b/%Y').upper(), 70)
        text(506, 147, 'MS-' + token[:6], 70)

        text(248, 721, day.strftime('%d/%m/%Y'))
        text(442, 721, 'MR-' + token[6:14], 123)

        score = overall(scores)

        for x, value in zip(
            [77, 172, 267, 362, 461],
            [*scores, score]
        ):
            text(x, 517, f'{value:.1f}', 24)

        text(551, 517, estimated_level(score), 24)

    else:
        score = int(sum(scores) / 4 + .5)

        practice_id = b32encode(
            bytes.fromhex(token)
        ).decode('ascii')[:6]

        text(352.5, 340.69, 'M-' + practice_id)
        text(502.5, 503.49, practice_level(score), 38)

        for (x, y), value in zip(
            [
                (225, 550),
                (345, 550),
                (226.5, 602),
                (345, 603.5),
                (498.75, 550.85)
            ],
            [*scores, score]
        ):
            text(x, y, value, 28)

        text(150, 665.13, display_date(issued))
        text(450, 664.32, display_date(expiration_date(issued)))

    if personal:
        for value, (x, y, w) in zip(
            personal['rows'],
            field_positions(band)
        ):
            text(
                x,
                y,
                value.upper(),
                w,
                '#141414' if band else '#000000'
            )

        if personal['photo']:
            x, y, w, h = portrait_box(band)

            c.drawImage(
                ImageReader(io.BytesIO(personal['photo'])),
                x,
                height - y - h,
                w,
                h
            )

    add_qr(
        c,
        height,
        url,
        (238, 566, 324, 652) if band else (225, 674, 325, 774)
    )

    # Reserved whitespace on each native A4 sheet; never rescale the artwork.
    if MARK not in page.extract_text():
        c.setFillColor('#202733')
        c.setFont('Helvetica-Bold', 18)

        c.drawCentredString(
            float(page.mediabox.width) / 2,
            height - (685 if band else 794),
            MARK
        )

    c.save()

    page.merge_page(PdfReader(stream).pages[0])

    writer.add_metadata({'/Title': MARK})

    result = io.BytesIO()
    writer.write(result)

    return result.getvalue()


def field_positions(band):
    return (
        [
            (108, 212, 315),
            (108, 250, 315),
            (108, 287, 175),
            (108, 334, 110),
            (313, 334, 15)
        ]
        if band else
        [
            (330, 397.75, 132),
            (225, 415.8, 237),
            (225, 433.86, 237),
            (225, 452.66, 237)
        ]
    )


def portrait_box(band):
    return (
        (468, 175, 96, 123)
        if band else
        (471, 360.277, 75, 96.465)
    )
```
