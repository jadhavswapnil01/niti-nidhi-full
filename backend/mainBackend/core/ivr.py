"""The phone line (IVR, the main-ivr server): it files complaints for callers, reads out their status and asks Sahayak.

The IVR server signs in with a shared key (IVR_API_KEY, the same value in backend/mainBackend/.env and main-ivr/.env),
not with a citizen's login. A complaint made by phone is linked to the caller's app account when their number is
registered; otherwise it is kept under one system account ("Phone caller") with the caller's number, and the caller
hears about it by SMS and through the phone line.
"""
import hmac
import logging
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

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
    """Consonant outline, so "hinjewadi", "hinjavadi" and "हिंजवडी" all become "hnjvd" (m and n are one sound here:
    पिंपरी is written with ं, which reads as n)."""
    s = re.sub(r'[^a-z]', '', latin).replace('w', 'v').replace('z', 'j').replace('ph', 'f').replace('m', 'n')
    s = re.sub(r'h(?=[^aeiou]|$)', '', s)
    s = re.sub(r'[aeiouy]', '', s)
    return re.sub(r'(.)\1+', r'\1', s)


def _plain(latin):
    """The letters with their vowels, spelled one way ("paani" = "pani")."""
    s = re.sub(r'[^a-z]', '', latin).replace('w', 'v').replace('z', 'j').replace('ph', 'f')
    s = s.replace('ee', 'i').replace('oo', 'u').replace('aa', 'a')
    return re.sub(r'(.)\1+', r'\1', s)


def _closeness(said, name):
    """How far what was said is from a place name (both in English letters), 0 = same; None = not this place.
    Short names need their vowels to agree as well, or पानी (water) would be Pune and दिन (day) Daund."""
    a, b = _outline(said), _outline(name)
    if not a or not b:
        return None
    d = _distance(a, b)
    if d > (0 if len(b) <= 3 else 1 if len(b) <= 6 else 2):
        return None
    if len(b) <= 3 and _distance(_plain(said), _plain(name)) > len(_plain(name)) // 4:
        return None
    return d / len(b)


def _distance(a, b):
    row = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, row[0] = row[0], i
        for j in range(1, len(b) + 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
    return row[len(b)]


def match_place(said, with_words=False):
    """The Location whose name sounds like something said ("हिंजवडी", "hinjewadi gaon", "पौड गाव में पाणी नाही"), or
    None. Every word, and every run of two or three words, is tried against each name and each part of a longer
    name ("पिंपरी" is Pimpri-Chinchwad). with_words=True returns (location, the words that matched) instead."""
    original = [w for w in re.split(r'[\s,.।?!]+', str(said or '')) if w]
    words = [_latin(w) for w in original]
    candidates = []
    for size in (1, 2, 3):
        for i in range(len(words) - size + 1):
            candidates.append((''.join(words[i:i + size]), ' '.join(original[i:i + size])))
    best = None  # (score, -specificity, location, words)
    for loc in Location.objects.all():
        full = _latin(loc.name)
        targets = [full] + [p for p in re.split(r'[\s\-]+', full) if len(_outline(p)) >= 4 and p != full]
        for target in targets:
            for cand, heard in candidates:
                score = _closeness(cand, target)
                if score is not None:
                    key = (score, -len(_outline(target)), loc, heard)
                    if best is None or key[:2] < best[:2]:
                        best = key
    if best is None:
        return (None, '') if with_words else None
    return (best[2], best[3]) if with_words else best[2]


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


# ---------------------------------------------------------------- the caller and what they said
def caller_info(phone):
    """For the greeting: is this number a registered citizen, which language they chose in the app, first name."""
    user = caller_account(phone)
    if not user:
        return {'registered': False, 'language': '', 'name': ''}
    from .models import CitizenProfile
    profile = CitizenProfile.objects.filter(user=user).first()
    # English is the profile's default, so only a Hindi or Marathi choice says something about the caller
    language = {'hindi': 'hi', 'marathi': 'mr'}.get(getattr(profile, 'language', ''), '')
    return {'registered': True, 'language': language, 'name': (user.first_name or '').strip()[:30]}


def complaint_check(text):
    """What the phone line needs while a caller describes a problem: the village if they said one, and whether
    someone may be in danger (then the caller is told to call 112 at once)."""
    from .ml import triage
    location, heard = match_place(text, with_words=True)
    return {'place': location.name if location else '', 'heard': heard, 'danger': triage.safety_reason(text)}


# ---------------------------------------------------------------- questions (Sahayak on the phone)
TOPICS = ('schemes', 'services', 'documents')
# Gemini runs here so the phone answer has a hard deadline: requests' timeouts are per network read, so a slow
# answer that trickles in could take far longer than they say
_LLM = ThreadPoolExecutor(max_workers=4, thread_name_prefix='phone-llm')
PHONE_SCHEME_MIN = 0.4    # weaker search hits are not read out ("Journalist Welfare Scheme" for a 7/12 question)
PHONE_HELP_DIRECT = 0.65  # a help note this close answers a services/documents question at once, without the LLM
SEVEN_TWELVE = {'english': 'seven twelve', 'hindi': 'सात बारा', 'marathi': 'सातबारा'}

SAY = {
    'english': {
        'greeting': 'Namaste! Ask your question about government schemes, services or documents.',
        'thanks': 'You are welcome. Ask anything else, or press 9 for the main menu.',
        'none': 'Sorry, there is no information on that here. Please ask in other words, or ask at your Gram Panchayat '
                'office.',
        'danger': 'If anyone is in danger right now, call 112 at once.',
        'one': 'Here is one scheme for your question.', 'many': 'Here are {n} schemes for your question.',
        'ordinals': ['First', 'Second', 'Third'],
        'more': 'To hear more about one of them, say its name.',
        'ask_more': 'Ask about its documents, or how to apply.',
    },
    'hindi': {
        'greeting': 'नमस्ते! सरकारी योजनाओं, सेवाओं या दस्तावेज़ों के बारे में अपना सवाल पूछिए।',
        'thanks': 'आपका स्वागत है। कुछ और पूछना हो तो पूछिए, या मुख्य मेनू के लिए 9 दबाइए।',
        'none': 'माफ़ कीजिए, इस बारे में जानकारी नहीं मिली। अपना सवाल दूसरे शब्दों में पूछिए, या ग्राम पंचायत कार्यालय में पूछिए।',
        'danger': 'अगर किसी की जान को अभी खतरा है, तो तुरंत 112 पर कॉल कीजिए।',
        'one': 'आपके सवाल से जुड़ी एक योजना मिली।', 'many': 'आपके सवाल से जुड़ी {n} योजनाएं मिलीं।',
        'ordinals': ['पहली', 'दूसरी', 'तीसरी'],
        'more': 'किसी योजना के बारे में और जानने के लिए उसका नाम बोलिए।',
        'ask_more': 'इसके दस्तावेज़ या आवेदन के बारे में पूछ सकते हैं।',
    },
    'marathi': {
        'greeting': 'नमस्कार! सरकारी योजना, सेवा किंवा कागदपत्रांबद्दल तुमचा प्रश्न विचारा.',
        'thanks': 'आपले स्वागत आहे. आणखी काही विचारायचे असेल तर विचारा, किंवा मुख्य मेनूसाठी 9 दाबा.',
        'none': 'माफ करा, याबद्दल माहिती मिळाली नाही. तुमचा प्रश्न वेगळ्या शब्दांत विचारा, किंवा ग्रामपंचायत कार्यालयात विचारा.',
        'danger': 'कोणाच्या जिवाला आत्ता धोका असेल तर लगेच 112 वर कॉल करा.',
        'one': 'तुमच्या प्रश्नाशी संबंधित एक योजना सापडली.', 'many': 'तुमच्या प्रश्नाशी संबंधित {n} योजना सापडल्या.',
        'ordinals': ['पहिली', 'दुसरी', 'तिसरी'],
        'more': 'एखाद्या योजनेबद्दल अधिक माहितीसाठी तिचे नाव सांगा.',
        'ask_more': 'तिची कागदपत्रे किंवा अर्ज कसा करायचा याबद्दल विचारू शकता.',
    },
}

# "इसके लिए कौन से दस्तावेज़ चाहिए": a follow-up about the scheme the caller just heard about
_EDGE_L, _EDGE_R = r'(?<![ऀ-ॣ०-ॿ\w])', r'(?![ऀ-ॣ०-ॿ\w])'
_THIS = re.compile(_EDGE_L + r'(?:इस|इसके|इसका|इसकी|इसमें|इसे|उस|उसके|उसका|उसकी|उसमें|उसे|यह योजना|इस योजना|याच्या|याचे|याची|'
                   r'याचा|यासाठी|या योजने\S*|ही योजना|हिच्या|हिचे|हिची|तिच्या|तिचे|तिची|त्याच्या|त्यासाठी|this|it|its|that|'
                   r'iske|iska|iski|iske liye|yasathi|tyasathi)' + _EDGE_R, re.IGNORECASE)
_FOLLOW_ASKS = [
    ('documents', re.compile(r'document|papers?|kagad|kagaz|dastavej|दस्तावेज|कागज|कागद|डॉक्युमेंट|डॉक्यूमेंट|दस्तऐवज', re.I)),
    ('eligibility', re.compile(r'eligib|qualif|patra|पात्र|कौन ले सकता|किसे मिल|किसको मिल|कोणाला मिळ|कोण घेऊ|who can', re.I)),
    ('apply', re.compile(r'apply|application|aavedan|avedan|arj|आवेदन|अर्ज|अप्लाई|कैसे मिल|कसा मिळ|कसे मिळ|कशी मिळ|कहाँ|कहां|'
                         r'कुठे|where|how (?:do|can|to)', re.I)),
    ('about', re.compile(r'बारे में|बद्दल|about|benefit|फायदा|फ़ायदा|लाभ|kitna|कितना|कितने|किती|पैसे|रुपये|amount|more', re.I)),
]


# the asking words around what a question is about ("विधवा पेंशन के लिए कौन से कागज़ लगते हैं" -> "विधवा पेंशन"): they
# drown the scheme's name in the search
_ASKING = re.compile(_EDGE_L + r'(?:के|की|का|को|लिए|कौन|कौनसे|कौनसी|से|सी|सा|क्या|कैसे|कहाँ|कहां|मिलेगा|मिलेगी|मिलता|मिलती|'
                     r'मिलते|चाहिए|लगते|लगती|लगता|लगेंगे|हैं|है|हो|करें|करना|करते|कागज़|कागज|कागजात|दस्तावेज़|दस्तावेज|'
                     r'डॉक्यूमेंट|आवेदन|अप्लाई|जानकारी|बताइए|बताओ|बताएं|मुझे|मेरे|मेरी|मेरा|में|पर|और|साठी|कोणती|कोणते|'
                     r'कोणत्या|काय|कसे|कसा|कशी|कुठे|मिळेल|मिळते|मिळतो|लागतात|लागते|आहे|आहेत|करायचा|करायचे|करायची|'
                     r'कागदपत्रे|कागदपत्र|दस्तऐवज|अर्ज|माहिती|सांगा|मला|माझ्या|माझी|what|which|are|is|the|for|of|a|an|'
                     r'documents?|papers?|needed|need|required|do|i|how|to|apply|get|where|can|tell|me|about|ke|ki|ka|liye|'
                     r'kaun|kya|kaise|chahiye|kagaz|kagad|lagte|hai|hain)' + _EDGE_R, re.IGNORECASE)


def _subject(question):
    """What the question is about, without the asking words; '' when nothing is left."""
    rest = ' '.join(_ASKING.sub(' ', re.sub(r'[?.,।!]', ' ', question)).split())
    return rest if rest and rest != question else ''


def _for_speech(text, limit=700, language='hindi'):
    text = re.sub(r'https?://\S+', ' ', str(text or ''))
    # bare web addresses ("(aaplesarkar.mahaonline.gov.in)") are no use when heard on a phone
    text = re.sub(r'\(?\b(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:gov\.in|nic\.in|gov|in|org|com)\b[^\s)]*\)?', ' ', text,
                  flags=re.IGNORECASE)
    # "7/12" is said "सातबारा"; "सातबारा (7/12) उतारा" would then say it twice
    text = re.sub(r'(?<!\d)7\s*/\s*12(?!\d)', SEVEN_TWELVE.get(language, '7/12'), text)
    text = re.sub(r'(\S+)\s*\(\s*\1\s*\)', r'\1', text)
    text = re.sub(r'[•*#_`>|]+', ' ', text)
    text = re.sub(r'([:.।?!,])\s*\n+\s*', r'\1 ', text)
    text = re.sub(r'\s*\n+\s*', '. ', text)
    text = re.sub(r'\.{2,}|…', '.', text)
    text = ' '.join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind('. '), cut.rfind('। '), cut.rfind('? '))
    return cut[:end + 1] if end > limit // 3 else cut


def _stop(lang):
    return '.' if lang in ('english', 'marathi') else '।'


def _item(text):
    """One document name as said in a list: no "2." in front, no full stop after (scraped lists have both)."""
    text = re.sub(r'(?<=[,;])\s*\d{1,2}[.)]\s+', ' ', str(text or ''))  # "Aadhaar card, 2. 7/12, 3. 8-A"
    text = re.sub(r'\s*\([^()]*\)', '', text)  # "आयु प्रमाण (स्कूल द्वारा जारी ...)" -> "आयु प्रमाण"
    text = re.sub(r'(?<!\d)\s*/\s*(?!\d)', ', ', text).replace('(', ' ').replace(')', ' ')
    text = re.sub(r'\s+([,.।])', r'\1', ' '.join(text.split()))
    return re.sub(r'^\s*\d{1,2}[.)]\s*', '', text).strip().rstrip('.।;:, ')


def _items(names, limit=6):
    """Document names to read out: an aside in brackets is dropped even when it runs over several entries."""
    out, inside = [], 0
    for name in names:
        kept = []
        for ch in str(name or ''):
            if ch == '(':
                inside += 1
            elif ch == ')':
                inside = max(0, inside - 1)
            elif not inside:
                kept.append(ch)
        item = _item(''.join(kept))
        if item:
            out.append(item)
    return out[:limit]


def _spoken_list(text, lang):
    """A heading with "• item" lines -> one sentence: "heading item, item, item."""
    lines = [x.strip() for x in str(text or '').split('\n') if x.strip()]
    items = _items(x.lstrip('•') for x in lines if x.startswith('•'))
    rest = [x for x in lines if not x.startswith('•')]
    if not items:
        return ' '.join(lines)
    head = rest[0] if rest else ''
    return ' '.join([head, ', '.join(items).rstrip('.।') + _stop(lang), *rest[1:]]).strip()


def _short_name(name):
    """A scheme's name as it is said: without the bracketed short form, the " - " subtitle and a full stop."""
    name = str(name or '').strip()
    name = re.sub(r'^(?:[A-Z]{2,6}|(?:[\u0900-\u097F]{1,3}\.\s*){2,6})\s*-\s*', '', name)  # "NSAP - Indira Gandhi ..."
    return (re.split(r'\s+-\s+|\s*\(', name)[0].strip() or name).rstrip(' ।.')


def _whole_sentences(english, said, limit=180):
    """The first sentences of a benefit summary, never one cut in the middle. The summary itself may stop
    mid-sentence ("..."), and so does its translation: that last piece is dropped."""
    parts = [p.strip() for p in re.split(r'(?<=[।.?!])\s+', str(said or '').replace('...', '…')) if p.strip()]
    if str(english or '').rstrip().endswith('...') and len(parts) > 1:
        parts = parts[:-1]
    out = ''
    for p in parts:
        if out and len(out) + len(p) > limit:
            break
        out = f'{out} {p}'.strip()
    return out.rstrip('….। ')


def _scheme_words(found, lang, docs=False):
    """{English text: text in the caller's language} for the scheme names, benefits (and documents) to read out."""
    from .assistant import _in_language
    from .scheme_matching import benefit_summary
    texts = []
    for _, s, _, _ in found['schemes'][:3]:
        texts += [s.name, benefit_summary(s.benefits or s.description)]
        if docs:
            texts += [d.document_name for d in s.required_documents.all()[:8]]
    return _in_language(texts, lang, wait=2.0)


def _from_data(found, lang, topic):
    """The answer from our own data, in the caller's language: a help note, the documents of a scheme, or the schemes
    found (names, and what the first one gives)."""
    from .assistant import FACTS, _verdict
    from .assistant_help import help_answer
    from .scheme_matching import benefit_summary
    say, stop = SAY[lang], _stop(lang)
    if found['help'] and not found['schemes']:
        return help_answer(found['help'], lang, phone=True)
    if not found['schemes']:
        return say['none']
    schemes = found['schemes'][:3]
    first = schemes[0][1]
    docs = [d.document_name for d in first.required_documents.all()[:8]] if topic == 'documents' else []
    tr = _scheme_words(found, lang, docs=bool(docs))
    name = _short_name(tr.get(first.name, first.name))
    benefit = benefit_summary(first.benefits or first.description)
    benefit = _whole_sentences(benefit, tr.get(benefit, benefit))
    if docs:
        items = _items(tr.get(d, d) for d in docs)
        lines = [FACTS[lang]['documents'].format(name=name) + ' ' + ', '.join(items) + stop]
        return ' '.join(lines + [say['ask_more']])
    if len(schemes) == 1:
        lines = [say['one'], f'{name}{stop} {benefit}{stop}']
        verdict = schemes[0][2]  # the caller's own profile, when their number is registered
        if verdict in ('eligible', 'not_eligible'):
            lines.append(FACTS[lang][verdict].format(name=name).rstrip(':').rstrip('.।') + stop)
        return ' '.join(lines + [say['ask_more']])
    ords = say['ordinals']
    lines = [say['many'].format(n=len(schemes)), f'{ords[0]}: {name}{stop} {benefit}{stop}']
    for i, (_, s, _, _) in enumerate(schemes[1:], start=1):
        lines.append(f'{ords[i]}: {_short_name(tr.get(s.name, s.name))}{stop}')
    return ' '.join(lines + [say['more']])


GENERIC_NOTES = ('documents_common', 'profile_matching', 'aaple_sarkar')


def _follow_up(question, last_scheme, user, lang, found):
    """A follow-up ("कौन से दस्तावेज़ चाहिए", "इसके लिए आवेदन कैसे करें") about the scheme just talked about,
    answered from the database. None when it is not one: it must say "this/इसके/याच्या", or be short and not be a
    question of its own ("राशन कार्ड कहाँ बनता है" finds its own help note)."""
    if not last_scheme:
        return None
    kind = next((k for k, rx in _FOLLOW_ASKS if rx.search(question)), None)
    if not kind:
        return None
    note = found['help'] if found['help'] and found['help']['id'] not in GENERIC_NOTES else None
    own_question = (note and found['help_sim'] >= 0.6) or (found['schemes'] and found['schemes'][0][0] >= 0.6
                                                           and str(found['schemes'][0][1].id) != str(last_scheme))
    if not (_THIS.search(question) or (len(question.split()) <= 5 and not own_question)):
        return None
    from .assistant import facts_reply
    facts = facts_reply({'scheme': last_scheme, 'ask': kind}, user, lang, phone=True)
    if not facts:
        return None
    card = facts['schemes'][0]
    text = _spoken_list(facts['answer'], lang).replace(card['name'], _short_name(card['name']), 1)
    return {'answer': _for_speech(text, 600, lang), 'mode': 'facts', 'schemes': [{'id': card['id'], 'name': card['name']}]}


def ask(question, language='hi', phone='', history=None, topic='schemes', last_scheme=None):
    """Sahayak's answer for the phone line, as plain sentences in the caller's language.

    topic: the menu option the caller chose (schemes / services / documents). last_scheme: id of the scheme the call
    was just about, for follow-ups. history: earlier turns of this call, [{role: user|assistant, text}].
    Answers come from our own data (help notes, schemes, their documents) unless Gemini writes one in time: the
    whole answer takes at most about IVR_LLM_SECONDS, so a caller is never kept waiting like the app's chat can be."""
    from django.conf import settings
    from . import assistant
    started = time.monotonic()
    lang = LANGUAGES.get(language, 'hindi')
    topic = topic if topic in TOPICS else 'schemes'
    question = ' '.join(str(question or '').split())[:1000]
    turns = [t for t in (history or []) if isinstance(t, dict)][-6:]
    user = caller_account(phone)

    def done(text, mode, schemes=(), danger=False):
        logger.info('phone answer: %s/%s, %s, %.1f s', topic, lang, mode, time.monotonic() - started)
        return {'answer': _for_speech(text, 700, lang), 'mode': mode, 'topic': topic, 'danger': danger,
                'schemes': [{'id': str(s.id), 'name': s.name} for s in schemes][:3]}

    kind = 'greeting' if assistant._GREETING.match(question) else 'thanks' if assistant._THANKS.match(question) else None
    if kind and len(question) <= 60:
        return done(SAY[lang][kind], 'quick')
    found = assistant.find(question, user, lang, topic=topic)
    found['schemes'] = [x for x in found['schemes'] if x[0] >= PHONE_SCHEME_MIN]
    subject = _subject(question) if not found['schemes'] and not (
        found['help'] and found['help_sim'] >= PHONE_HELP_DIRECT) else ''
    if subject:  # nothing clear: search again on what the question is about
        again = assistant.find(subject, user, lang, topic=topic)
        found['schemes'] = [x for x in again['schemes'] if x[0] >= PHONE_SCHEME_MIN]
    follow = _follow_up(question, last_scheme, user, lang, found)
    if follow:
        logger.info('phone answer: %s/%s, facts, %.1f s', topic, lang, time.monotonic() - started)
        return {**follow, 'topic': topic, 'danger': False}
    danger = bool(found['danger'])
    lead = SAY[lang]['danger'] + ' ' if danger else ''
    schemes = [s for _, s, _, _ in found['schemes']]
    note = found['help']
    # a services/documents question with a note that fits, or an urgent note (fraud, emergency): read it at once
    if note and (not found['schemes'] or note['id'] in assistant.URGENT_HELP
                 or (topic != 'schemes' and found['help_sim'] >= PHONE_HELP_DIRECT)):
        from .assistant_help import help_answer
        return done(lead + help_answer(note, lang, phone=True), 'help', danger=danger)
    if not found['schemes'] and not note:
        return done(lead + SAY[lang]['none'], 'none', danger=danger)

    cache_lang = f'ph{topic[0]}-{lang[:2]}'
    cached = assistant._cache_get(question, found, cache_lang, turns)
    if cached:
        by_id = {str(s.id): s for s in schemes}
        return done(cached['answer'], 'ai', [by_id[i] for i in cached.get('ids', []) if i in by_id], danger)
    # the answer from our data is made first; Gemini gets what is left of IVR_LLM_SECONDS for the whole answer
    from_data = _from_data(found, lang, topic)
    left = settings.IVR_LLM_SECONDS - (time.monotonic() - started)
    text, used = (None, None)
    if left >= 1.5:
        job = _LLM.submit(assistant._gemini, lang, turns, question, assistant._context(found, lang, phone=True),
                          phone=True, topic=topic, model=settings.GEMINI_PHONE_MODEL, seconds=left)
        try:
            text, used = job.result(timeout=left)
        except FutureTimeout:
            logger.warning('Gemini over the phone limit (%.1f s); reading the answer from our data', left)
    if text:
        mentioned = [found['schemes'][i - 1][1] for i in dict.fromkeys(used or []) if 0 < i <= len(found['schemes'])]
        mentioned = mentioned or schemes[:1]
        text = _for_speech(text, 700, lang)
        assistant._cache_put(question, found, cache_lang, turns, {'answer': text, 'mode': 'ai',
                                                                  'ids': [str(s.id) for s in mentioned]})
        return done(text, 'ai', mentioned, danger)
    return done(lead + from_data, 'search', schemes, danger)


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
