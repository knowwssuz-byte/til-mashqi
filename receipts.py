"""Validate uploaded payment receipts and store a safe, private image."""
import base64
import binascii
import hashlib
import io

from PIL import Image, ImageOps

from accounts import AccountError, data_path
from cloud_store import Conflict

MAX_RECEIPT_BYTES = 1_500_000


def save_receipt(store, login, request_id, encoded):
    if not isinstance(encoded, str) or not encoded:
        raise AccountError(400, 'To‘lov chekini yuklang.')
    if len(encoded) > 4 * ((MAX_RECEIPT_BYTES + 2) // 3):
        raise AccountError(413, 'Chek rasmi 1,5 MB dan oshmasin.')
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_RECEIPT_BYTES:
            raise AccountError(413, 'Chek rasmi 1,5 MB dan oshmasin.')
        with Image.open(io.BytesIO(raw), formats=('PNG', 'JPEG', 'WEBP')) as source:
            if source.width * source.height > 16_000_000 or source.width < 20 or source.height < 20:
                raise ValueError
            image = ImageOps.exif_transpose(source)
            image.thumbnail((1800, 2200))
            pixels = image.convert('RGBA')
            flattened = Image.new('RGB', pixels.size, 'white')
            flattened.paste(pixels, mask=pixels.getchannel('A'))
            output = io.BytesIO()
            flattened.save(output, 'JPEG', quality=91, optimize=True)
    except (OSError, ValueError, binascii.Error, Image.DecompressionBombError):
        raise AccountError(400, 'Chekni PNG, JPG yoki WebP rasm sifatida yuklang.') from None
    digest = hashlib.sha256(flattened.tobytes() + str(flattened.size).encode()).hexdigest()
    owner = hashlib.sha256(login.encode()).hexdigest()[:24]
    path = data_path(f'receipts/{owner}/{request_id}-{digest}.jpg')
    try:
        store.write_bytes(path, output.getvalue(), 'image/jpeg')
    except Conflict:
        pass
    return path
