"""What the app shows from the server, in the citizen's language (Hindi or Marathi).

The English stays where it is; translations are stored in `translations` (core.models.Translation), keyed by the
English text, and made by the translation service on this machine (translator/: AI4Bharat's IndicTrans2, open
source). Nothing is sent to an outside service. Three ways in:

* pages: views run their answer through localize(). Texts not translated yet are translated on the spot, waiting
  at most TRANSLATE_WAIT_SECONDS; whatever is not ready by then is shown in English this once.
* background: the 'translate' scheduler job (and `manage.py translate_content`) works through everything, most
  useful first, so new schemes, news and jobs are translated soon after they arrive, and edited text again.
* pushes: notification titles and messages go out in each recipient's language.

Only the citizen app asks for a language (X-App-Language header); the dashboard keeps getting English.
"""
import hashlib
import logging
import re
import time
from datetime import timedelta
from itertools import islice

import requests
from django.conf import settings
from django.db.models import Count
from django.utils import timezone

from .models import Translation

logger = logging.getLogger(__name__)

LANGS = ('hindi', 'marathi')
_LATIN = re.compile(r'[A-Za-z]')

# what each kind of answer shows, most important first (that order is also the order of translating)
SCHEME_FIELDS = ('name', 'benefits', 'ministry', 'reasons.text', 'eligibility', 'description', 'application_process',
                 'exclusions', 'required_documents.document_name', 'required_documents')
SCHEME_CARD_FIELDS = ('name', 'benefits')
JOB_FIELDS = ('title', 'department', 'location_text', 'salary_range', 'eligibility', 'description')
NEWS_FIELDS = ('title', 'publishing_authority', 'content')
NOTIFICATION_FIELDS = ('title', 'message')
COMPLAINT_FIELDS = ('resolution_notes', 'escalation_reason', 'assigned_department', 'history.comments')


def enabled():
    return bool(settings.TRANSLATOR_URL)


def key(text):
    return hashlib.sha1(text.encode('utf-8')).hexdigest()


def needs(text):
    """English words worth translating (not a number, a code or text already in Devanagari)."""
    return isinstance(text, str) and sum(1 for _ in islice(_LATIN.finditer(text), 2)) >= 2


def _unique(texts):
    return list(dict.fromkeys(t.strip() for t in texts if needs(t)))


def _chunks(texts, max_texts, max_chars):
    chunk, size = [], 0
    for t in texts:
        if chunk and (len(chunk) >= max_texts or size + len(t) > max_chars):
            yield chunk
            chunk, size = [], 0
        chunk.append(t)
        size += len(t)
    if chunk:
        yield chunk


# ------------------------------------------------------------------ the translation service
_down_until = 0.0


def _service(texts, lang, urgent, timeout, beams=None):
    """Translations in the same order, or None when the service is off, busy past the timeout or failing.
    beams: a smaller beam search for long background text (faster); None = the service's best setting."""
    global _down_until
    if not enabled() or time.monotonic() < _down_until:
        return None
    body = {'texts': texts, 'target': lang, 'urgent': urgent}
    if beams:
        body['beams'] = beams
    try:
        r = requests.post(f'{settings.TRANSLATOR_URL}/translate', json=body, timeout=(2, timeout))
    except requests.Timeout:
        return None  # busy: the service keeps what it finished, so asking again later is quick
    except requests.RequestException:
        _down_until = time.monotonic() + 30  # not running: do not make every page wait for it
        return None
    if r.status_code == 503:  # still loading the model
        _down_until = time.monotonic() + 10
        return None
    if r.status_code != 200:
        logger.warning('Translation service answered %s: %s', r.status_code, r.text[:200])
        return None
    out = r.json().get('translations')
    return out if isinstance(out, list) and len(out) == len(texts) else None


def service_ready():
    if not enabled():
        return False
    try:
        return bool(requests.get(f'{settings.TRANSLATOR_URL}/health', timeout=3).json().get('ready'))
    except (requests.RequestException, ValueError):
        return False


def lookup(texts, lang):
    """{text: translation} for the texts already done. Text the current translator kept in English maps to itself;
    text an older translator kept in English counts as not done, so it is tried again."""
    by_key = {}
    for t in texts:
        by_key.setdefault(key(t), t)
    keys = list(by_key)
    found = {}
    engine = settings.TRANSLATOR_ENGINE
    for i in range(0, len(keys), 1000):
        rows = Translation.objects.filter(lang=lang, source_hash__in=keys[i:i + 1000]).values_list(
            'source_hash', 'text', 'kept', 'engine')
        for h, text, kept, made_by in rows:
            if not kept or made_by == engine:
                found[by_key[h]] = text
    return found


def _store(chunk, out, lang, done):
    """Saves what came back; returns how many were really translated."""
    rows, translated = [], 0
    engine = settings.TRANSLATOR_ENGINE
    for src, text in zip(chunk, out):
        text = (text or '').strip()
        if not text:
            continue
        # unchanged = the translator kept the English (a figure it could not carry over safely): remembered as
        # kept, so it is not sent again until a different translator is installed
        kept = text == src
        translated += not kept
        done[src] = text
        rows.append(Translation(source_hash=key(src), lang=lang, text=text, kept=kept, engine=engine))
    Translation.objects.bulk_create(rows, update_conflicts=True, unique_fields=['source_hash', 'lang'],
                                    update_fields=['text', 'kept', 'engine'])
    return translated


def translate(texts, lang, wait=None):
    """{text: translation} (keys are the stripped texts). Waits at most `wait` seconds for missing ones."""
    texts = _unique(texts)
    if lang not in LANGS or not texts or not enabled():
        return {}
    done = lookup(texts, lang)
    missing = [t for t in texts if t not in done]
    deadline = time.monotonic() + (settings.TRANSLATE_WAIT_SECONDS if wait is None else wait)
    # small chunks, so what is finished before the deadline is kept
    for chunk in _chunks(missing, 16, 2500):
        left = deadline - time.monotonic()
        if left < 0.5:
            break
        out = _service(chunk, lang, urgent=True, timeout=left)
        if out is None:
            break
        _store(chunk, out, lang, done)
    return done


# ------------------------------------------------------------------ answers to the app
def request_language(request):
    """The citizen app says which language it shows; citizens on an older app get their saved language."""
    lang = str(request.headers.get('X-App-Language') or request.GET.get('lang') or '').lower()
    if lang in ('english', *LANGS):
        return lang
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated and getattr(user, 'role', '') == 'citizen':
        from .models import CitizenProfile
        saved = CitizenProfile.objects.filter(user=user).values_list('language', flat=True).first()
        if saved in LANGS:
            return saved
    return 'english'


def _collect(node, parts, out):
    if isinstance(node, list):
        for item in node:
            _collect(item, parts, out)
        return
    if not isinstance(node, dict) or not parts or parts[0] not in node:
        return
    value = node[parts[0]]
    if len(parts) > 1:
        _collect(value, parts[1:], out)
    elif isinstance(value, str):
        if needs(value):
            out.append((node, parts[0]))
    elif isinstance(value, list):  # a list of strings ("required_documents": ["Aadhaar card", ...])
        out.extend((value, i) for i, x in enumerate(value) if needs(x))


def localize(data, lang, fields, wait=None):
    """Replace the given fields (dotted paths into dicts and lists) with their translations, in place."""
    if lang not in LANGS or data is None or not enabled():
        return data
    root = data['results'] if isinstance(data, dict) and isinstance(data.get('results'), list) else data
    slots = []
    for path in fields:
        _collect(root, path.split('.'), slots)
    if not slots:
        return data
    done = translate([c[k] for c, k in slots], lang, wait)
    for container, k in slots:
        text = done.get(container[k].strip())
        if text:
            container[k] = text
    return data


class Localized:
    """Viewset mixin: GET answers (and the POST actions named in localized_actions) in the citizen's language."""
    localized_fields = ()
    localized_actions = ()

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        try:
            if (self.localized_fields and enabled() and 200 <= response.status_code < 300
                    and getattr(response, 'data', None) is not None
                    and (request.method == 'GET' or getattr(self, 'action', None) in self.localized_actions)):
                lang = request_language(request)
                if lang != 'english':
                    localize(response.data, lang, self.localized_fields)
        except Exception:  # a translation problem must never break the page: it stays in English
            logger.exception('Could not translate the answer')
        return response


# ------------------------------------------------------------------ catching up in the background
def backlog():
    """(what, [texts]) groups in the order they are worth translating."""
    from .models import Complaint, ComplaintHistory, JobVacancy, NewsItem, Notification, Scheme, SchemeDocument
    from .scheme_matching import benefit_summary
    now = timezone.now()
    yield 'notifications', [t for pair in Notification.objects.filter(
        recipient__role='citizen', created_at__gte=now - timedelta(days=90)).values_list('title', 'message') for t in pair]
    yield 'news', [t for row in NewsItem.objects.filter(is_active=True).order_by('-published_at')
                   .values_list(*NEWS_FIELDS) for t in row]
    yield 'jobs', [t for row in JobVacancy.objects.order_by('-posted_at').values_list(*JOB_FIELDS) for t in row]
    yield 'complaint replies', [t for row in Complaint.objects.filter(created_at__gte=now - timedelta(days=365)).values_list(
        'resolution_notes', 'escalation_reason', 'assigned_department') for t in row if t] + \
        [c for c in ComplaintHistory.objects.filter(timestamp__gte=now - timedelta(days=365)).values_list('comments', flat=True) if c]
    # schemes: those citizens saved first, then the newest
    order = list(Scheme.objects.filter(status='active').annotate(saves=Count('saved_by'))
                 .order_by('-saves', '-created_at').values_list('id', flat=True))
    cards = {r[0]: r[1:] for r in Scheme.objects.filter(status='active').values_list('id', 'name', 'benefits', 'description', 'ministry')}
    yield 'scheme names', [t for sid in order for t in (cards[sid][0], benefit_summary(cards[sid][1] or cards[sid][2]), cards[sid][3])]
    yield 'documents', list(SchemeDocument.objects.filter(scheme__status='active').values_list('document_name', flat=True).distinct())
    for i in range(0, len(order), 25):
        rows = Scheme.objects.filter(id__in=order[i:i + 25]).values_list(
            'id', 'eligibility', 'benefits', 'description', 'application_process', 'exclusions')
        by_id = {r[0]: r[1:] for r in rows}
        yield 'scheme details', [t for sid in order[i:i + 25] if sid in by_id for t in by_id[sid]]


def run_backlog(seconds=240, langs=LANGS):
    """Translate what is still missing for up to `seconds`. Returns counts for the job log."""
    if not enabled():
        return {'note': 'translation is off (TRANSLATOR_URL is empty)'}
    if not service_ready():
        return {'note': 'translation service is not running (translator/server.py)'}
    deadline = time.monotonic() + seconds
    stats = {'translated': 0, 'waiting': 0}
    stopped = False
    for what, texts in backlog():
        texts = _unique(texts)
        # the long scheme details are most of the work: a narrower beam search makes them much faster
        beams = settings.TRANSLATE_BULK_BEAMS if what == 'scheme details' else None
        for lang in langs:
            done = lookup(texts, lang)
            missing = [t for t in texts if t not in done]
            for chunk in _chunks(missing, 60, 12000):
                if stopped or time.monotonic() > deadline:
                    stats['waiting'] += len(chunk)
                    continue
                out = _service(chunk, lang, urgent=False, timeout=600, beams=beams)
                if out is None:
                    stopped = True
                    stats['waiting'] += len(chunk)
                    continue
                stats['translated'] += _store(chunk, out, lang, done)
                stats[what] = stats.get(what, 0) + len(chunk)
    if stopped:
        stats['note'] = 'the translation service stopped answering'
    return stats
