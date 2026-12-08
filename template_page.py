"""Prepare a reusable CEFR page, keeping the uploaded artwork and its own markings."""
import io
from collections import deque
from contextlib import closing
from functools import lru_cache

import pypdfium2 as pdfium
import pypdfium2.raw as pdfc
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import (ContentStream, DecodedStreamObject, DictionaryObject, NameObject)
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from report import PHOTO, QR, TEMPLATE, _pdfium_lock

WIDTH, HEIGHT = 595.28, 841.89
SCALE = 2.4
# Writing areas in top-left A4 coordinates. Their printed outlines and labels
# sit outside these rectangles. The three name rows share a single area.
VALUE_AREAS = (
    (320, 325, 466, 345), (268, 381, 466, 404), (216, 404, 465, 463),
    (160, 489, 263, 509), (465, 489, 546, 511),
    (222, 530, 263, 563), (342, 530, 385, 563), (496, 531, 538, 564),
    (223, 581, 264, 614), (342, 582, 385, 614),
    (135, 644, 280, 675), (441, 644, 550, 675), (323, 696, 550, 733),
)
MEDIA_AREAS = (PHOTO, QR)


def contains(region, box, tolerance=0):
    x, y, X, Y = region
    l, t, r, b = box
    return x-tolerance <= l and y-tolerance <= t and r <= X+tolerance and b <= Y+tolerance


def flatten_printed_annotations(page):
    # Copy a stamp or a fixed field's visible appearance only. Actions, links
    # and field dictionaries are deliberately absent from the prepared page.
    annotations = page.pop('/Annots', None)
    if not annotations:
        return
    resources = page['/Resources']
    objects = resources.get('/XObject')
    if objects is None:
        objects = DictionaryObject()
        resources[NameObject('/XObject')] = objects
    else:
        objects = objects.get_object()
    pieces = []
    for i, ref in enumerate(annotations.get_object()):
        ann = ref.get_object()
        if ann.get('/Subtype') in ('/Link', '/Popup') or int(ann.get('/F', 0)) & 3:
            continue
        if ann.get('/Subtype') == '/Widget' and not page.rotation and '/Rect' in ann:
            left, bottom, right, top = map(float, ann['/Rect'])
            box = page.cropbox
            sx, sy = WIDTH/float(box.width), HEIGHT/float(box.height)
            area = ((left-float(box.left))*sx, (float(box.top)-top)*sy,
                    (right-float(box.left))*sx, (float(box.top)-bottom)*sy)
            if any(contains(target, area, 5) for target in (*VALUE_AREAS, *MEDIA_AREAS)):
                continue
        appearance = ann.get('/AP')
        if not appearance:
            continue
        normal = appearance.get_object().get('/N')
        if not normal:
            continue
        stream = normal.get_object()
        if '/BBox' not in stream:
            normal = stream.get(ann.get('/AS', '/Off'))
            if not normal:
                continue
            stream = normal.get_object()
        if '/BBox' not in stream or '/Rect' not in ann:
            continue
        x, y, X, Y = map(float, ann['/Rect'])
        matrix = pdfium.PdfMatrix(*map(float, stream.get('/Matrix', (1,0,0,1,0,0))))
        l, b, r, t = matrix.on_rect(*map(float, stream['/BBox']))
        if r <= l or t <= b or X <= x or Y <= y:
            continue
        name = '/UploadAppearance' + str(i)
        while name in objects:
            name += '_'
        objects[NameObject(name)] = normal
        sx, sy = (X-x)/(r-l), (Y-y)/(t-b)
        pieces.append(f'q {sx:.9f} 0 0 {sy:.9f} {x-sx*l:.9f} {y-sy*b:.9f} cm {name} Do Q'.encode())
    if pieces:
        content = page.get_contents()
        joined = DecodedStreamObject()
        joined.set_data(b'\n'.join([b'q', content.get_data() if content else b'', b'Q', *pieces]))
        page[NameObject('/Contents')] = joined


def remove_previous_stamp(page):
    # Detect the complete v1 drawing command, including its transform and
    # opacity. A user's native or image-based watermark is separate artwork.
    content = page.get_contents()
    if content is None:
        return
    ops = content.operations
    signature = (b'q', b'cm', b'rg', b'gs', b'BT', b'Tf', b'TL', b'ET',
                 b'BT', b'Tm', b'Tj', b'T*', b'ET', b'Q')
    states = page['/Resources'].get('/ExtGState')
    if not states:
        return
    for i in range(len(ops)-len(signature), -1, -1):
        if ops[i][1] != b'q' or tuple(op for _,op in ops[i:i+len(signature)]) != signature:
            continue
        m, rgb, gs = ops[i+1][0], ops[i+2][0], ops[i+3][0][0]
        if (str(ops[i+10][0][0]) == 'NAMUNA' and float(ops[i+5][0][1]) == 63
                and tuple(map(float,rgb)) == (.26,.29,.3)
                and tuple(map(float,m)) == (.866025,.5,-.5,.866025,297.64,421)
                and float(states.get_object()[gs].get('/ca',1)) == .22):
            del ops[i:i+len(signature)]
    content.operations = ops
    page[NameObject('/Contents')] = content


def normalized_page(raw, legacy):
    reader = PdfReader(io.BytesIO(raw), strict=False)
    page = reader.pages[0]
    if legacy or (reader.metadata and reader.metadata.title == 'NAMUNA · sertifikat'):
        remove_previous_stamp(page)
    # Widgets in the uploaded example belong to the old record. The working
    # page contains only printable artwork and has no inherited document actions.
    flatten_printed_annotations(page)
    if page.rotation:
        page.transfer_rotation_to_content()
    box = page.cropbox
    transform = Transformation().translate(-float(box.left), -float(box.bottom)).scale(
        WIDTH/float(box.width), HEIGHT/float(box.height))
    writer = PdfWriter()
    paper = writer.add_blank_page(WIDTH, HEIGHT)
    paper.merge_transformed_page(page, transform)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def partition_objects(page):
    """Remove values/old media, then split remaining text from page artwork."""
    text, art = [], []
    def walk(parent, matrix):
        for obj in list(page.get_objects(form=parent, level=parent.level+1 if parent else 0, max_depth=1)):
            left, bottom, right, top = matrix.on_rect(*obj.get_bounds())
            box = (left, HEIGHT-top, right, HEIGHT-bottom)
            local = obj.get_matrix().multiply(matrix)
            is_text = obj.type == pdfc.FPDF_PAGEOBJ_TEXT
            horizontal = abs(local.b) <= .12*max(.01, abs(local.a))
            cy = HEIGHT-(top+bottom)/2
            field_text = is_text and horizontal and any(
                (contains(area, box, 2.2) or
                 (area[0]-2 <= left <= area[2]-2 and right <= area[2]+12 and
                  area[1]-1 <= cy <= area[3]+1 and top-bottom <= 17)) for area in VALUE_AREAS)
            media = any(contains(area, box, 1.0) for area in MEDIA_AREAS)
            if field_text or media:
                page.remove_obj(obj)
                obj.close()
            elif obj.type == pdfc.FPDF_PAGEOBJ_FORM:
                walk(obj, local)
            elif is_text and horizontal and any(
                area[1] < cy < area[3] and min(right, area[2])-max(left, area[0]) > 3
                for area in VALUE_AREAS):
                # A single text object may contain both a label and its value.
                # Rasterise this object only; the field pixels will be cleared.
                art.append(obj)
            elif is_text:
                text.append(obj)
            else:
                art.append(obj)
    walk(None, pdfium.PdfMatrix())
    return text, art


def strip_unused_artwork(page):
    """PDFium can retain source image resources after deleting their painting operators."""
    def trim(stream, resources, seen):
        if not resources:
            return
        operators = ContentStream(stream, page.pdf).operations if stream is not None else []
        for category, commands in (('/XObject', (b'Do',)), ('/Pattern', (b'scn', b'SCN'))):
            dictionary = resources.get(category)
            if dictionary is None:
                continue
            dictionary = dictionary.get_object()
            used = {str(v[-1]) for v, op in operators if op in commands and v}
            for name in list(dictionary):
                if name not in used:
                    del dictionary[name]
                elif category == '/XObject':
                    obj = dictionary[name]
                    if obj.get('/Subtype') == '/Form' and id(obj) not in seen:
                        seen.add(id(obj))
                        trim(obj, obj.get('/Resources', {}).get_object() if '/Resources' in obj else None, seen)
    trim(page.get('/Contents'), page['/Resources'], set())


def page_pixels(page, scale):
    with closing(page.render(scale=scale, draw_annots=False)) as bitmap:
        return bitmap.to_pil().convert('RGB').copy()


@lru_cache(maxsize=1)
def media_reference():
    with pdfium.PdfDocument(TEMPLATE) as doc, closing(doc[0]) as page:
        pic = page_pixels(page, SCALE)
    return tuple(pic.crop(pixel_box(area)) for area in MEDIA_AREAS)


def pixel_box(area):
    return tuple(round(v*SCALE) for v in area)


def clear_media(pic):
    for area, reference in zip(MEDIA_AREAS, media_reference()):
        region = pic.crop(pixel_box(area))
        if all(lo == hi for lo, hi in region.getextrema()):
            continue
        if ImageChops.difference(region, reference).getbbox():
            return False
    return True


def native_page(doc, page):
    page.gen_content()
    out = io.BytesIO()
    doc.save(out)
    result = PdfReader(io.BytesIO(out.getvalue())).pages[0]
    strip_unused_artwork(result)
    return result


def save_native(page):
    writer = PdfWriter()
    writer.add_page(page)
    writer.add_metadata({'/Title':'CEFR shabloni'})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def split_page(raw, legacy):
    # PDFium is process-global. All handles remain under the preview renderer's lock.
    with _pdfium_lock, pdfium.PdfDocument(normalized_page(raw, legacy)) as doc, closing(doc[0]) as page:
        text, art = partition_objects(page)
        expected = page_pixels(page, 1)
        for obj in text:
            if not pdfc.FPDFPageObj_SetIsActive(obj, 0):
                raise ValueError('Could not isolate PDF artwork')
        background = page_pixels(page, SCALE)
        for obj in text:
            if not pdfc.FPDFPageObj_SetIsActive(obj, 1):
                raise ValueError('Could not restore source labels')
        if not any(obj.type == pdfc.FPDF_PAGEOBJ_TEXT for obj in art) and clear_media(background):
            if not any(ink_patch(background, area)[2].getbbox() for area in VALUE_AREAS):
                # Preserve vector artwork and the original image resolution where
                # PDFium can serialize this exact page (including tiling patterns).
                candidate = save_native(native_page(doc, page))
                with pdfium.PdfDocument(candidate) as check, closing(check[0]) as view:
                    difference = ImageChops.difference(expected, page_pixels(view, 1))
                if max(ImageStat.Stat(difference).mean) < .015 and max(hi for _, hi in difference.getextrema()) < 8:
                    return candidate, None, None
        if not text:
            return None, background, None
        for obj in art:
            page.remove_obj(obj)
            obj.close()
        return None, background, native_page(doc, page)


def glyph_mask(region):
    """Find text-size dark components; keep long rules and large watermark strokes."""
    gray = region.convert('L')
    binary = gray.point(lambda value: 255 if value < 161 else 0)
    w, h = binary.size
    flags = bytearray(binary.tobytes())
    result = bytearray(len(flags))
    for i in range(len(flags)):
        if flags[i] == 0:
            continue
        flags[i] = 0
        queue, pixels = deque([i]), [i]
        x0 = x1 = i % w
        y0 = y1 = i // w
        while queue:
            pos = queue.popleft()
            y, x = divmod(pos, w)
            x0, x1 = min(x0, x), max(x1, x)
            y0, y1 = min(y0, y), max(y1, y)
            for ny in range(max(0, y-1), min(h, y+2)):
                for nx in range(max(0, x-1), min(w, x+2)):
                    k = ny*w+nx
                    if flags[k]:
                        flags[k] = 0
                        queue.append(k)
                        pixels.append(k)
        if y1-y0 > 16*SCALE or x1-x0 > 65*SCALE:
            continue
        # A long straight rule has no letter-sized variations.
        if (x1-x0 > 9*SCALE and y1-y0 < 1.5*SCALE) or (y1-y0 > 9*SCALE and x1-x0 < .8*SCALE):
            continue
        for k in pixels:
            result[k] = 255
    return Image.frombytes('L', (w, h), bytes(result)).filter(ImageFilter.MaxFilter(7))


def ink_patch(image, area):
    # Read outside the writing area to distinguish a crossing rule or mark from
    # a glyph. Interpolate only erased ink, using the paper around that glyph.
    bounds = pixel_box(area)
    x, y, X, Y = bounds
    margin = round(8*SCALE)
    box = (x-margin, y-margin, X+margin, Y+margin)
    patch = image.crop(box)
    mask = glyph_mask(patch)
    interior = Image.new('L', patch.size)
    ImageDraw.Draw(interior).rectangle((margin,margin,X-x+margin-1,Y-y+margin-1), fill=255)
    return box, patch, ImageChops.multiply(mask, interior)


def restore_ink(image, area):
    box, patch, pending = ink_patch(image, area)
    if not pending.getbbox():
        return
    # Fill from known neighbours in successive rings. Never sample old ink.
    width = patch.width
    pixels = patch.load()
    missing = {i for i, p in enumerate(pending.tobytes()) if p}
    while missing:
        updates = {}
        for pos in missing:
            neighbours = [pixels[n % width, n // width] for n in
                          (pos-1, pos+1, pos-width, pos+width) if n not in missing]
            if neighbours:
                updates[pos] = tuple(sum(c)//len(c) for c in zip(*neighbours))
        for pos, value in updates.items():
            pixels[pos % width, pos // width] = value
        missing.difference_update(updates)
    image.paste(patch, box[:2], pending)


def prepare_template(raw, *, legacy=False):
    native, background, labels = split_page(raw, legacy)
    if native is not None:
        return native
    for area in VALUE_AREAS:
        restore_ink(background, area)
    # Both rectangles are fully repainted by the renderer. Remove even the
    # underlying raster portrait/QR, so they cannot be recovered from the PDF.
    draw = ImageDraw.Draw(background)
    for area in MEDIA_AREAS:
        x, y, X, Y = (round(n*SCALE) for n in area)
        draw.rectangle((x,y,X-1,Y-1), fill='white')
    encoded = io.BytesIO()
    for quality in (94, 86, 74):
        encoded.seek(0); encoded.truncate()
        background.save(encoded, 'JPEG', quality=quality, subsampling=0, optimize=True)
        if encoded.tell() <= 2_650_000:
            break
    artwork = io.BytesIO()
    c = Canvas(artwork, pagesize=(WIDTH,HEIGHT), pageCompression=1, invariant=1)
    c.drawImage(ImageReader(io.BytesIO(encoded.getvalue())), 0, 0, WIDTH, HEIGHT)
    c.showPage(); c.save()
    writer = PdfWriter()
    page = writer.add_page(PdfReader(io.BytesIO(artwork.getvalue())).pages[0])
    if labels is not None:
        page.merge_page(labels)
    writer.add_metadata({'/Title':'CEFR shabloni'})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
