"""Shared image decoding for the library and assistant imports."""
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from .services import MapError

MAX_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 40_000_000


def decode(file):
    if not file or file.size > MAX_BYTES:
        raise MapError('Choose an image up to 25 MB.')
    try:
        with Image.open(file) as original:
            if original.format not in {'PNG', 'JPEG', 'WEBP', 'TIFF'} or original.width * original.height > MAX_PIXELS:
                raise MapError('Invalid image.')
            with ImageOps.exif_transpose(original) as oriented:
                oriented.load()
                with oriented.convert('RGBA') as image:
                    output = BytesIO()
                    image.save(output, 'PNG')
                    return {'data': output.getvalue(), 'width': image.width, 'height': image.height}
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as error:
        raise MapError('Invalid image.') from error
