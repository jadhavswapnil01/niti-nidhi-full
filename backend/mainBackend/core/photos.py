"""Photos citizens attach to complaints.

Every photo is opened and saved again as a JPEG no larger than 1600 px. That proves it really is an image,
keeps uploads small for village internet, and drops the EXIF block (which can hold the GPS position of
the citizen's home and the phone model).
"""
import io
import uuid

from django.core.files.base import ContentFile

MAX_BYTES = 8 * 1024 * 1024  # before re-encoding; phone cameras produce 3-6 MB
MAX_SIDE = 1600
PHOTOS_PER_COMPLAINT = 3


class PhotoError(ValueError):
    pass


def clean_photo(upload):
    """Returns a ContentFile with a re-encoded JPEG, or raises PhotoError with a message for the citizen."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if upload is None:
        raise PhotoError('Choose a photo to attach.')
    if upload.size > MAX_BYTES:
        raise PhotoError('This photo is too large. Please choose one under 8 MB.')
    try:
        img = Image.open(upload)
        img.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise PhotoError('This file is not a photo we can read. Please attach a JPG or PNG picture.')
    if img.width * img.height > 50_000_000:
        raise PhotoError('This photo is too large.')
    img = ImageOps.exif_transpose(img)  # keep the orientation the phone showed, then drop EXIF
    if img.mode not in ('RGB', 'L'):
        background = Image.new('RGB', img.size, 'white')
        background.paste(img, mask=img.getchannel('A') if 'A' in img.getbands() else None)
        img = background
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=82, optimize=True)
    return ContentFile(out.getvalue(), name=f'{uuid.uuid4().hex}.jpg')
