"""Fill the citizen profile from a photo of a certificate (income, caste, ration card, 7/12 land record).

Privacy rules, enforced here and not left to the model:
- The photo is read once in memory and never saved; nothing about it is logged.
- Aadhaar cards are refused (the model is asked to recognise them and we stop there).
- Any 12-digit number that looks like an Aadhaar number is removed from everything returned.
- Nothing is written to the profile here: the app shows each suggestion and the citizen chooses what to keep.
"""
import base64
import io
import json
import logging
import re

import requests
from django.conf import settings

from .models import Location

logger = logging.getLogger(__name__)

MAX_BYTES = 8 * 1024 * 1024
DOC_TYPES = ['income_certificate', 'caste_certificate', 'ration_card', 'land_record_7_12', 'aadhaar', 'other']
AADHAAR_LIKE = re.compile(r'(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)')

PROMPT = (
    "You help a citizen of Maharashtra, India fill their own profile from a photo of one of their documents. "
    "Read the document and return JSON only.\n"
    "- document_type: income_certificate, caste_certificate, ration_card, land_record_7_12 (7/12 extract, satbara), "
    "aadhaar (an Aadhaar card or e-Aadhaar letter) or other.\n"
    "- If it is an Aadhaar card, return only the document_type and leave every other field null.\n"
    "- holder_name: the person the document is about, in English letters if printed.\n"
    "- annual_income_rupees: the yearly family income stated on an income certificate, as a number.\n"
    "- caste_category: the reservation category stated (SC, ST, OBC, VJNT, NT, SBC, EWS, General/Open).\n"
    "- ration_card_type: AAY, BPL, PHH, APL, yellow, saffron or white, if it is a ration card.\n"
    "- land_area_hectares: total area on a 7/12 extract in hectares (H.R.: 1 hectare = 100 ares).\n"
    "- district, taluka, village: as printed, in English letters.\n"
    "Use null for anything not clearly printed. Never copy Aadhaar numbers, bank account numbers or other ID numbers."
)
SCHEMA = {
    'type': 'OBJECT',
    'properties': {
        'document_type': {'type': 'STRING', 'enum': DOC_TYPES},
        'holder_name': {'type': 'STRING', 'nullable': True},
        'annual_income_rupees': {'type': 'NUMBER', 'nullable': True},
        'caste_category': {'type': 'STRING', 'nullable': True},
        'ration_card_type': {'type': 'STRING', 'nullable': True},
        'land_area_hectares': {'type': 'NUMBER', 'nullable': True},
        'district': {'type': 'STRING', 'nullable': True},
        'taluka': {'type': 'STRING', 'nullable': True},
        'village': {'type': 'STRING', 'nullable': True},
    },
    'required': ['document_type'],
}
CATEGORY = {'sc': 'sc', 'st': 'st', 'obc': 'obc', 'vjnt': 'vjnt', 'vj': 'vjnt', 'nt': 'vjnt', 'dt': 'vjnt', 'sbc': 'vjnt',
            'ews': 'ews', 'general': 'general', 'open': 'general'}


class ScanError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _prepare(upload):
    """Returns (mime, bytes). Photos are re-encoded (proves it is an image, shrinks it, drops EXIF)."""
    if upload is None:
        raise ScanError('no_file', 'Choose a photo of the document.')
    if upload.size > MAX_BYTES:
        raise ScanError('too_big', 'This file is too large. Please use one under 8 MB.')
    head = upload.read(5)
    upload.seek(0)
    if head == b'%PDF-':
        return 'application/pdf', upload.read()
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        img = Image.open(upload)
        img.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise ScanError('not_image', 'This file is not a photo or PDF we can read.')
    img = ImageOps.exif_transpose(img).convert('RGB')
    img.thumbnail((2000, 2000))
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=85)
    return 'image/jpeg', out.getvalue()


def _scrub(value):
    if isinstance(value, str):
        return AADHAAR_LIKE.sub('', value).strip() or None
    return value


def _read(mime, data):
    from .assistant import GEMINI_URL
    if not settings.GEMINI_API_KEY:
        raise ScanError('unavailable', 'Reading documents is not available right now.', status=503)
    config = {'temperature': 0, 'maxOutputTokens': 800, 'responseMimeType': 'application/json', 'responseSchema': SCHEMA}
    if settings.GEMINI_THINKING:
        config['thinkingConfig'] = {'thinkingLevel': settings.GEMINI_THINKING}
    body = {'contents': [{'role': 'user', 'parts': [
        {'inline_data': {'mime_type': mime, 'data': base64.b64encode(data).decode()}}, {'text': PROMPT}]}],
        'generationConfig': config}
    try:
        r = requests.post(GEMINI_URL.format(model=settings.GEMINI_MODEL), json=body, timeout=40,
                          headers={'x-goog-api-key': settings.GEMINI_API_KEY, 'Content-Type': 'application/json'})
        if r.status_code != 200:
            logger.warning('Document reading failed with HTTP %s', r.status_code)  # never log the content
            raise ScanError('unavailable', 'Could not read the document right now. Please try again.', status=503)
        text = ''.join(p.get('text', '') for p in r.json()['candidates'][0]['content']['parts'])
        return json.loads(text)
    except (requests.RequestException, KeyError, IndexError, ValueError):
        logger.warning('Document reading failed')
        raise ScanError('unreadable', 'Could not read this document. Try a clearer, well-lit photo.', status=422)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def suggestions(found):
    """Turn what was read into profile changes the citizen can accept one by one."""
    out = []
    income = _num(found.get('annual_income_rupees'))
    if income and 1000 <= income <= 100_000_000:
        out.append({'field': 'annual_income', 'value': int(round(income)), 'display': f'Rs {int(round(income)):,}'})
    cat = re.sub(r'[^a-z]', '', str(found.get('caste_category') or '').lower())
    if cat in CATEGORY:
        out.append({'field': 'category', 'value': CATEGORY[cat], 'display': found['caste_category']})
    ration = str(found.get('ration_card_type') or '').lower()
    if any(w in ration for w in ('aay', 'antyodaya', 'bpl', 'yellow')):
        out.append({'field': 'bpl', 'value': True, 'display': found['ration_card_type']})
    elif 'white' in ration:
        out.append({'field': 'bpl', 'value': False, 'display': found['ration_card_type']})
    land = _num(found.get('land_area_hectares'))
    if found.get('document_type') == 'land_record_7_12' and land and land > 0:
        out.append({'field': 'occupation', 'value': 'farmer', 'display': f'{land:g} ha of land'})
        out.append({'field': 'residence', 'value': 'rural', 'display': found.get('village') or ''})
    village = (found.get('village') or '').strip()
    if village:
        loc = Location.objects.filter(name__iexact=village).first()
        if loc:
            out.append({'field': 'village', 'value': str(loc.id), 'display': loc.name})
    return out


def scan(upload):
    mime, data = _prepare(upload)
    found = {k: _scrub(v) for k, v in (_read(mime, data) or {}).items()}
    if found.get('document_type') == 'aadhaar':
        raise ScanError('aadhaar', 'This looks like an Aadhaar card. For your safety we do not read Aadhaar. Please use an '
                                   'income certificate, caste certificate, ration card or 7/12 extract.')
    return {
        'document_type': found.get('document_type') or 'other',
        'holder_name': found.get('holder_name'),
        'suggestions': suggestions(found),
    }
