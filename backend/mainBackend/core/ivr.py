"""The phone line (IVR, the main-ivr server): it files complaints for callers, reads out their status and asks Sahayak.

The IVR server signs in with a shared key (IVR_API_KEY, the same value in backend/mainBackend/.env and main-ivr/.env),
not with a citizen's login. A complaint made by phone is linked to the caller's app account when their number is
registered; otherwise it is kept under one system account ("Phone caller") with the caller's number, and the caller
hears about it by SMS and through the phone line.
"""
import hmac
import logging
import re
import unicodedata

from django.conf import settings
from django.db.models import Q

from . import complaint_ai
from .calling import normalize_phone
from .models import Complaint, Location, User

logger = logging.getLogger(__name__)

SYSTEM_USERNAME = 'ivr_caller'
SYSTEM_PHONE = '+910000000000'
LANGUAGES = {'hi': 'hindi', 'en': 'english', 'mr': 'marathi', 'hindi': 'hindi', 'english': 'english', 'marathi': 'marathi'}
CATEGORIES = {c for c, _ in Complaint.CATEGORY_CHOICES}


def key_ok(request):
    expected = getattr(settings, 'IVR_API_KEY', '') or ''
    given = request.headers.get('X-IVR-Key', '')
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


def system_user():
    """The account that holds complaints from callers who have no app account. It cannot sign in."""
    user, created = User.objects.get_or_create(username=SYSTEM_USERNAME, defaults={
        'phone_number': SYSTEM_PHONE, 'role': 'citizen', 'first_name': 'Phone', 'last_name': 'caller', 'is_active': False,
        'email': 'ivr-caller@nitinidhi.local'})
    if created:
        user.set_unusable_password()
        user.save(update_fields=['password'])
    return user


def is_phone_only(complaint):
    return complaint.citizen.username == SYSTEM_USERNAME


def caller_account(phone):
    """The registered citizen with this phone number, if any."""
    number = normalize_phone(phone)
    if not number:
        return None
    return User.objects.filter(phone_number=number, role='citizen', is_active=True).first()


# ---------------------------------------------------------------- village names
# Callers say the village in Hindi/Marathi or English; place names are stored in English letters ("Hinjewadi").
_LETTERS = {
    'अ': 'a', 'आ': 'a', 'इ': 'i', 'ई': 'i', 'उ': 'u', 'ऊ': 'u', 'ऋ': 'ri', 'ए': 'e', 'ऐ': 'ai', 'ओ': 'o', 'औ': 'au', 'ऑ': 'o',
    'क': 'k', 'ख': 'kh', 'ग': 'g', 'घ': 'gh', 'ङ': 'n', 'च': 'ch', 'छ': 'chh', 'ज': 'j', 'झ': 'jh', 'ञ': 'n', 'ट': 't',
    'ठ': 'th', 'ड': 'd', 'ढ': 'dh', 'ण': 'n', 'त': 't', 'थ': 'th', 'द': 'd', 'ध': 'dh', 'न': 'n', 'प': 'p', 'फ': 'ph',
    'ब': 'b', 'भ': 'bh', 'म': 'm', 'य': 'y', 'र': 'r', 'ल': 'l', 'ळ': 'l', 'व': 'v', 'श': 'sh', 'ष': 'sh', 'स': 's', 'ह': 'h',
    'ा': 'a', 'ि': 'i', 'ी': 'i', 'ु': 'u', 'ू': 'u', 'ृ': 'ri', 'े': 'e', 'ै': 'ai', 'ो': 'o', 'ौ': 'au', 'ॉ': 'o',
    'ं': 'n', 'ँ': 'n', 'ः': 'h', '्': '', '़': '',
}


def _latin(text):
    text = unicodedata.normalize('NFC', str(text or '')).lower()
    return ''.join(_LETTERS.get(ch, ch) for ch in text)


def _outline(latin):
    """Consonant outline, so "hinjewadi", "hinjavadi" and "हिंजवडी" all become "hnjvd"."""
    s = re.sub(r'[^a-z]', '', latin).replace('w', 'v').replace('z', 'j').replace('ph', 'f')
    s = re.sub(r'h(?=[^aeiou]|$)', '', s)
    s = re.sub(r'[aeiouy]', '', s)
    return re.sub(r'(.)\1+', r'\1', s)


def _distance(a, b):
    row = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, row[0] = row[0], i
        for j in range(1, len(b) + 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
    return row[len(b)]


def match_place(said):
    """The Location whose name sounds like what was said ("हिंजवडी", "hinjewadi gaon"), or None."""
    heard = _latin(said)
    words = [w for w in re.split(r'[\s,.]+', heard) if w]
    if not words:
        return None
    candidates = [_outline(heard)] + [_outline(w) for w in words]
    best, best_score = None, None
    for loc in Location.objects.all():
        name = _outline(_latin(loc.name))
        if not name:
            continue
        score = min(_distance(c, name) for c in candidates if c) / max(len(name), 2)
        if best_score is None or score < best_score:
            best, best_score = loc, score
    return best if best_score is not None and best_score <= 0.34 else None


def resolve_location(place, user):
    """(location, how): the place said on the call, else the caller's own village, else the district office."""
    found = match_place(place) if place else None
    if found:
        return found, 'said'
    if user and user.panchayat_id:
        return user.panchayat, 'profile'
    name = getattr(settings, 'IVR_FALLBACK_LOCATION', 'Pune')
    fallback = (Location.objects.filter(name__iexact=name).first() or Location.objects.filter(is_urban=True).first()
                or Location.objects.first())
    return fallback, 'fallback'


# ---------------------------------------------------------------- complaints
def file_complaint(phone, description, title='', category='', place='', language='hi'):
    """Create a complaint for a caller. Returns the Complaint. Raises ValueError for unusable input."""
    description = ' '.join(str(description or '').split())[:2000]
    if len(description) < 5:
        raise ValueError('The problem was not described.')
    number = normalize_phone(phone) or str(phone or '')[:17]
    user = caller_account(phone)
    location, how = resolve_location(place, user)
    if location is None:
        raise ValueError('No places are set up yet.')
    category = category if category in CATEGORIES else ''
    if not category:
        guess = complaint_ai.suggest(f'{title}. {description}').get('suggestion') or {}
        category = guess.get('category') if guess.get('category') in CATEGORIES else 'welfare_schemes'
    if place and how != 'said':
        description = f'{description}\n\nPlace as said on the call: {place}'
    citizen = user or system_user()
    name = (user.get_full_name() or user.username) if user else 'Phone caller'
    return Complaint.objects.create(
        title=(' '.join(str(title or '').split()) or description)[:300], description=description, category=category,
        location=location, citizen=citizen, citizen_name=name, citizen_phone=number, is_urban=location.is_urban)


def complaints_for(phone, limit=3):
    number = normalize_phone(phone)
    if not number:
        return []
    user = caller_account(number)
    q = Q(citizen_phone=number) | (Q(citizen=user) if user else Q(pk__in=[]))
    return list(Complaint.objects.filter(q).order_by('-created_at')[:limit])


# ---------------------------------------------------------------- questions (Sahayak on the phone)
def _for_speech(text, limit=700):
    text = re.sub(r'https?://\S+', ' ', str(text or ''))
    # bare web addresses ("(aaplesarkar.mahaonline.gov.in)") are no use when heard on a phone
    text = re.sub(r'\(?\b(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:gov\.in|nic\.in|gov|in|org|com)\b[^\s)]*\)?', ' ', text,
                  flags=re.IGNORECASE)
    text = re.sub(r'[•*#_`>]+', ' ', text)
    text = re.sub(r'([:.।?!,])\s*\n+\s*', r'\1 ', text)
    text = re.sub(r'\s*\n+\s*', '. ', text)
    text = ' '.join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind('. '), cut.rfind('। '), cut.rfind('? '))
    return cut[:end + 1] if end > limit // 3 else cut


def ask(question, language='hi', phone='', history=None):
    """Sahayak's answer as plain sentences for the phone (eligibility uses the caller's profile if registered).
    history: earlier turns of this call, [{role: user|assistant, text}]."""
    from .assistant import answer
    turns = [t for t in (history or []) if isinstance(t, dict)][-6:]
    result = answer(str(question or '')[:1000], user=caller_account(phone), language=LANGUAGES.get(language, 'hindi'),
                    history=turns, phone=True)
    return {'answer': _for_speech(result['answer']), 'mode': result['mode'],
            'schemes': [s['name'] for s in result.get('schemes', [])][:3]}


# ---------------------------------------------------------------- telling the citizen
def tell_citizen(complaint, title, message, notification_type='complaint_update'):
    """App notification for registered citizens; an SMS for people who complained by phone."""
    from .notifications import notify
    if not is_phone_only(complaint):
        return notify(complaint.citizen, title, message, notification_type, complaint)
    number = normalize_phone(complaint.citizen_phone)
    if not number:
        return None
    from .twilio_service import twilio_service
    message = message.replace(' Please tell us how we did.', '')  # rating needs the app
    result = twilio_service.send_sms(number, f'NitiNidhi: {message}')
    if not result.get('success'):
        logger.info('SMS to phone caller not sent: %s', result.get('error'))
    return None
