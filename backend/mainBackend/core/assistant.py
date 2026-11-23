"""The in-app assistant: answers questions about schemes and services, grounded in our own data.

1. Find the schemes that fit the question: multilingual embeddings (a Hindi or Marathi question finds English
   scheme text), plus a small bonus when words of the question appear in a scheme's name.
2. Check each one against the citizen's saved profile with the same rules the rest of the app uses.
3. Ask Gemini to answer using only those schemes and our help notes. Only scheme facts and the verdicts go to
   Gemini, never the citizen's profile, name or phone number.
4. Without a Gemini key, or if the call fails, answer from the search results alone (help note or scheme list).
"""
import hashlib
import json
import logging
import re
import threading
import time

import numpy as np
import requests
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Max

from .assistant_help import HELP, help_answer
from .ml import triage
from .ml.embeddings import embed, from_bytes, to_bytes
from .models import CitizenProfile, Scheme, SchemeVector
from .scheme_matching import benefit_summary, evaluate

logger = logging.getLogger(__name__)

LANG_NAME = {'english': 'English', 'hindi': 'Hindi', 'marathi': 'Marathi'}
TOP_SCHEMES = 5
CONTEXT_SCHEMES = 4  # schemes described to the LLM (fewer words in = a faster answer)
# time limits for the LLM: connecting, the first words (streamed), and the whole answer; then the search answer
LLM_CONNECT_S, LLM_FIRST_WORDS_S, LLM_TOTAL_S = 3, 7, 15
HELP_MIN_SIM = 0.55
URGENT_HELP = ('fraud', 'emergency')
GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
GEMINI_STREAM_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse'
_lock = threading.Lock()
_index = {}


# ------------------------------------------------------------------ scheme index
def scheme_text(s):
    tags = ', '.join(str(t) for t in (s.tags or [])[:8])
    return '. '.join(x for x in [s.name, tags, s.description[:400], s.benefits[:250]] if x)


def _hash(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _model_name():
    return 'fake' if settings.ML_FAKE_EMBEDDINGS else settings.ML_EMBED_MODEL


def index_schemes(limit=None, batch=128, log=None):
    """Embed schemes that are new or changed since they were last embedded. Returns how many were (re)indexed."""
    model = _model_name()
    have = {sv['scheme_id']: (sv['content_hash'], sv['model_name'])
            for sv in SchemeVector.objects.values('scheme_id', 'content_hash', 'model_name')}
    todo = []
    for s in Scheme.objects.filter(status='active').only('id', 'name', 'tags', 'description', 'benefits').iterator():
        text = scheme_text(s)
        h = _hash(text)
        if have.get(s.id) != (h, model):
            todo.append((s.id, text, h))
        if limit and len(todo) >= limit:
            break
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        vecs = embed([t for _, t, _ in part])
        for (sid, _, h), v in zip(part, vecs):
            SchemeVector.objects.update_or_create(scheme_id=sid, defaults={'vector': to_bytes(v), 'model_name': model, 'content_hash': h})
        if log:
            log(f'indexed {min(i + batch, len(todo))}/{len(todo)}')
    return len(todo)


def _matrix():
    """All scheme vectors as one matrix, cached until the index changes."""
    model = _model_name()
    stamp = SchemeVector.objects.filter(model_name=model).aggregate(n=Max('updated_at'))['n']
    count = SchemeVector.objects.filter(model_name=model).count()
    key = (model, count, stamp)
    cached = _index.get('m')
    if cached and cached[0] == key:
        return cached[1], cached[2]
    with _lock:
        rows = list(SchemeVector.objects.filter(model_name=model, scheme__status='active').values_list('scheme_id', 'vector'))
        ids = [r[0] for r in rows]
        mat = np.vstack([from_bytes(r[1]) for r in rows]) if rows else np.zeros((0, 384), dtype=np.float32)
        _index['m'] = (key, ids, mat)
    return ids, mat


# ------------------------------------------------------------------ help notes
def _help_matrix():
    model = _model_name()
    cached = _index.get('help')
    if cached and cached[0] == model:
        return cached[1], cached[2]
    owners, texts = [], []
    for h in HELP:
        for q in h['q']:
            owners.append(h['id'])
            texts.append(q)
    mat = embed(texts)
    _index['help'] = (model, owners, mat)
    return owners, mat


def best_help(qvec, query=''):
    """The help note closest to the question. A note with `needs` words is only used when the question has one of
    them (the fraud note needs words like OTP or "asked for money", so "money to build a house" is not fraud)."""
    owners, mat = _help_matrix()
    if not len(owners):
        return None, 0.0
    sims = mat @ qvec
    q = query.lower()
    for i in np.argsort(-sims):
        h = next(x for x in HELP if x['id'] == owners[i])
        if not h.get('needs') or any(w in q for w in h['needs']):
            return h, float(sims[i])
    return None, 0.0


# ------------------------------------------------------------------ small talk, answered at once
_GREETING = re.compile(r'^\W*(hi+|hello+|hey|hii+|namaste|namaskar|namaskaar|ram ram|jai hind|good (morning|afternoon|evening)|'
                       r'नमस्ते|नमस्कार|राम राम|जय हिंद|हॅलो|हैलो|हेलो|सुप्रभात|शुभ प्रभात)( (ji|जी|sahayak|सहायक))?\W*$', re.I)
_THANKS = re.compile(r'^\W*((ok(ay)?|ठीक है|बरं|ठीक आहे)[ ,]*)?(thanks?( a lot)?|thank (you|u)( so much| very much)?|dhanyavad|dhanyawad|'
                     r'shukriya|धन्यवाद|शुक्रिया|आभार|आभारी आहे|खूप धन्यवाद|बहुत धन्यवाद)( (ji|जी))?\W*$', re.I)
QUICK = {
    'greeting': {
        'english': 'Namaste! Ask me about government schemes, your complaints or certificates. You can type or speak '
                   'in English, Hindi or Marathi.',
        'hindi': 'नमस्ते! सरकारी योजनाओं, अपनी शिकायतों या प्रमाणपत्रों के बारे में पूछें। आप हिंदी, मराठी या अंग्रेज़ी में लिख या बोल सकते हैं।',
        'marathi': 'नमस्कार! सरकारी योजना, तुमच्या तक्रारी किंवा प्रमाणपत्रांबद्दल विचारा. तुम्ही मराठी, हिंदी किंवा इंग्रजीत लिहू किंवा बोलू शकता.',
    },
    'thanks': {
        'english': 'You are welcome. Ask me anything else any time.',
        'hindi': 'आपका स्वागत है। कभी भी कुछ और पूछें।',
        'marathi': 'आपले स्वागत आहे. कधीही आणखी काही विचारा.',
    },
}


def quick_reply(question, language='english'):
    """A greeting or a thank-you on its own gets its answer at once, without searching or the LLM. None otherwise."""
    q = str(question or '').strip()
    if len(q) > 60:
        return None
    kind = 'greeting' if _GREETING.match(q) else 'thanks' if _THANKS.match(q) else None
    return QUICK[kind].get(language, QUICK[kind]['english']) if kind else None


# ------------------------------------------------------------------ search
_WORD = re.compile(r'[\w\u0900-\u097F]{2,}')
_STOP = set('the and for are you your with what which how can get from this that there any about give want need tell '
            'scheme schemes yojana yojna is in of to me my do does i a an'.split())

# Short forms people type for well-known schemes.
ABBREVIATIONS = {
    'pm': 'pradhan mantri', 'pmay': 'pradhan mantri awas yojana', 'pmfby': 'pradhan mantri fasal bima yojana crop insurance',
    'pmjay': 'ayushman bharat pradhan mantri jan arogya yojana', 'pmkisan': 'pradhan mantri kisan samman nidhi',
    'nsap': 'national social assistance programme old age pension', 'mgnrega': 'mahatma gandhi national rural employment guarantee',
    'nrega': 'mahatma gandhi national rural employment guarantee', 'kcc': 'kisan credit card', 'apy': 'atal pension yojana',
    'mjpjay': 'mahatma jyotiba phule jan arogya yojana', 'ujjwala': 'pradhan mantri ujjwala yojana lpg gas',
}

# Everyday Hindi / Marathi / romanised words and the English words schemes are written in. The embedding model
# reads Hindi well but Marathi and romanised text less well, so the English words are searched as well.
GLOSSARY = {
    'crop': ['पीक', 'फसल', 'fasal', 'pik'], 'insurance': ['विमा', 'बीमा', 'bima', 'vima'],
    'pension': ['पेंशन', 'पेन्शन', 'निवृत्ती', 'pension'],
    'old age senior citizen': ['वृद्ध', 'बुजुर्ग', 'ज्येष्ठ', 'म्हातार', 'बुढ़ाप', 'बुढाप', 'budhap', 'bujurg'],
    'scholarship': ['छात्रवृत्ति', 'शिष्यवृत्ती', 'scholarship', 'chhatravrutti', 'shishyavrutti'],
    'student education': ['शिक्षा', 'शिक्षण', 'पढ़ाई', 'शाळा', 'कॉलेज', 'padhai', 'shikshan'],
    'house housing awas': ['घर', 'आवास', 'घरकुल', 'मकान', 'ghar', 'gharkul', 'makan'],
    'farmer agriculture': ['किसान', 'शेतकरी', 'खेती', 'शेती', 'kisan', 'shetkari', 'kheti', 'sheti'],
    'tractor farm machinery mechanization': ['ट्रैक्टर', 'ट्रॅक्टर', 'tractor', 'यंत्र', 'औजार'],
    'loan credit': ['कर्ज', 'ऋण', 'लोन', 'karj', 'loan'], 'pregnant maternity': ['गर्भवती', 'प्रसूती', 'प्रसव', 'garbhvati'],
    'widow pension': ['विधवा', 'vidhva', 'vidhwa'], 'disability disabled': ['दिव्यांग', 'अपंग', 'विकलांग', 'divyang', 'apang'],
    'girl daughter': ['बेटी', 'मुलगी', 'लड़की', 'मुली', 'beti', 'mulgi', 'ladki'], 'women': ['महिला', 'स्त्री', 'mahila'],
    'well irrigation': ['कुआं', 'विहीर', 'सिंचाई', 'सिंचन', 'kuan', 'vihir', 'sinchai'],
    'farm pond irrigation': ['शेततळ', 'शेत तळ', 'तालाब', 'तलाव', 'shettal', 'shet tal', 'talab', 'talav'],
    'subsidy': ['अनुदान', 'सब्सिडी', 'सबसिडी', 'anudan', 'subsidy'],
    'every year annual income support': ['दरवर्षी', 'हर साल', 'हर वर्ष', 'सालाना', 'वार्षिक', 'har saal', 'har sal', 'salana'], 'seeds': ['बीज', 'बियाणे', 'beej', 'biyane'],
    'fertilizer': ['खाद', 'खत', 'khad'], 'cattle livestock dairy': ['गाय', 'भैंस', 'म्हैस', 'पशु', 'जनावर', 'दूध', 'gay', 'janavar'],
    'toilet sanitation': ['शौचालय', 'संडास', 'shauchalay'], 'lpg gas cooking': ['गैस', 'गॅस', 'सिलेंडर', 'gas', 'cylinder'],
    'solar electricity': ['सौर', 'बिजली', 'वीज', 'solar', 'bijli'], 'employment job': ['रोजगार', 'नौकरी', 'नोकरी', 'rojgar', 'naukri'],
    'business self employment': ['व्यवसाय', 'धंधा', 'उद्योग', 'dhanda', 'vyavsay'], 'health hospital treatment': ['इलाज', 'उपचार', 'अस्पताल', 'दवाखाना', 'रुग्णालय', 'ilaj', 'davakhana'],
    'marriage': ['विवाह', 'शादी', 'लग्न', 'shaadi', 'lagna'], 'fisheries fisherman': ['मछली', 'मासे', 'मच्छीमार', 'machhli'],
    'tribal scheduled tribe': ['आदिवासी', 'adivasi'], 'ration food grain': ['राशन', 'रेशन', 'अनाज', 'धान्य', 'ration'],
    'skill training': ['प्रशिक्षण', 'कौशल', 'कौशल्य', 'training'], 'girl child savings': ['सुकन्या', 'sukanya'],
}
_GLOSS = [(eng, [w.lower() for w in words]) for eng, words in GLOSSARY.items()]

# "for my daughter / mother / son..." - the person's own profile says nothing about whether the scheme fits.
FAMILY = re.compile(r'\b(?:daughter|son|mother|father|wife|husband|child|children|kids|parents|grandmother|grandfather|'
                    r'sister|brother|beti|beta|maa|mummy|papa|patni|pati|mulgi|mulga|aai|vadil|baba)\b'
                    r'|बेटी|बेटा|बेटे|माँ|मां|पिता|पिताजी|पत्नी|पति|बच्चे|बच्चों|मुलगी|मुलगा|मुलांना|मुलीला|आई|वडील|वडिल|बायको|नवरा|बहीण|भाऊ',
                    re.IGNORECASE)


def expand_query(query):
    """English words to search for in addition to the question itself."""
    q = query.lower()
    extra = []
    for w in _WORD.findall(q):
        if w in ABBREVIATIONS:
            extra.append(ABBREVIATIONS[w])
    for eng, words in _GLOSS:
        if any(w in q for w in words):
            extra.append(eng)
    return ' '.join(extra)


def query_vector(query):
    """Embedding of the question; mixed with its English keywords when it has any."""
    extra = expand_query(query)
    vecs = triage.dense_features([query, extra] if extra else [query])
    v = vecs[0] + 0.8 * vecs[1] if extra else vecs[0]
    return v / (np.linalg.norm(v) or 1.0), vecs[0], extra


def _name_words(text):
    words = {w.lower() for w in _WORD.findall(text)} - _STOP
    out = set()
    for w in words:
        out |= set(ABBREVIATIONS.get(w, w).split())
    return out


def search_schemes(query, qvec, extra='', state='Maharashtra', k=TOP_SCHEMES * 3):
    """[(confidence, Scheme)]: keywords in three languages + meaning + names, merged (core/search_index.py)."""
    from . import search_index
    return search_index.search(query, state=state, k=k, qvec=qvec, extra=extra)


def _verdict(scheme, profile):
    if not profile:
        return 'unknown', []
    verdict, reasons, _ = evaluate(scheme, profile)
    return verdict, reasons


def find(query, user=None, language='english', topic=None):
    """Search only: the schemes and help note for a question, with the citizen's eligibility for each scheme.
    topic: what the phone caller chose in the menu (schemes / services / documents); for services and documents a
    help note that fits wins over schemes, unless the question names a scheme."""
    query = str(query or '').strip()[:1000]
    qvec, plain, extra = query_vector(query)
    cp = CitizenProfile.objects.filter(user=user).first() if user and user.is_authenticated else None
    profile = cp.as_matching_profile() if cp else None
    state = (profile or {}).get('state') or 'Maharashtra'
    for_family = bool(FAMILY.search(query))
    results = []
    for score, s in search_schemes(query, qvec, extra, state):
        verdict, reasons = ('family', []) if for_family else _verdict(s, profile)
        # a clear "not for you" is pushed down, but kept: people often ask about one scheme by name
        rank = score - (0.15 if verdict == 'not_eligible' else 0) + (0.03 if verdict == 'eligible' else 0)
        results.append((rank, score, s, verdict, reasons))
    results.sort(key=lambda r: -r[0])
    help_item, help_sim = best_help(plain, query)  # help notes are matched on the question as asked
    schemes = [(score, s, verdict, reasons) for _, score, s, verdict, reasons in results[:TOP_SCHEMES]]
    if help_item and help_sim >= 0.7 and (not schemes or schemes[0][0] < 0.62):
        schemes = []  # a how-to question ("how do I get an income certificate") - scheme hits would only be noise
    # a scheme that fits the question clearly better than any help note wins ("money to build a house" is about
    # housing schemes, not a how-to); urgent notes (fraud, emergency) are kept whenever their words are there
    service_question = topic in ('services', 'documents') and help_item and help_sim >= 0.6
    if service_question and schemes and schemes[0][0] < 0.85:
        schemes = []  # "राशन कार्ड कैसे बनवाएं" on the services line: the note answers it
    elif help_item and schemes and help_item['id'] not in URGENT_HELP and schemes[0][0] >= help_sim + 0.03:
        help_item = None
    return {
        'schemes': schemes,
        'help': help_item if help_item and help_sim >= HELP_MIN_SIM else None,
        'help_sim': help_sim,
        'danger': question_danger(query),
        'profile_filled': bool(cp),
        'for_family': for_family,
        'profile': profile,  # for the answer cache (never sent to the LLM)
        'qvec': plain,
    }


# A question that names a certificate, a scheme or insurance is about paperwork, not an emergency happening now:
# "death certificate", "accident insurance", "scheme for pregnant women", "flood relief".
_PAPERWORK = re.compile(r'certif|praman|प्रमाण|दाखल|dakhl|dakhal|scheme|yojana|yojna|योजन|bima|insurance|बीमा|विमा|vima|'
                        r'pension|पेंशन|पेन्शन|anudan|अनुदान|subsid|relief|मुआवज|नुकसान भरपाई|compensation|registration|'
                        r'नोंदणी|पंजीकरण|पंजीयन', re.IGNORECASE)


_PAPERWORK_RULES = ('injury or death', 'pregnant woman / emergency transport', 'flood / washed away')


def question_danger(query):
    """Why the question may be about someone in danger right now ('' if not). A live wire or a fire is always
    a danger, even in a question about a scheme."""
    reason = triage.safety_reason(query)
    return '' if reason in _PAPERWORK_RULES and _PAPERWORK.search(query or '') else reason


def warm_up():
    """Build the keyword index and the help-note vectors and load the small model now, so the first citizen to ask
    after a restart does not wait ~10 s for them. Run in the background when the server starts (core/apps.py)."""
    try:
        find('pension for farmers')
    except Exception:
        logger.warning('Search warm-up failed; the first question builds the index instead', exc_info=True)


# ------------------------------------------------------------------ answer
VERDICT_TEXT = {
    'eligible': 'matches this user\'s profile',
    'maybe': 'may match this user\'s profile; these points are not known yet: {unknown}',
    'not_eligible': 'does NOT match this user\'s profile because of: {failed}',
    'unknown': 'the user has not filled a profile, so eligibility is not checked',
    'family': 'the question is about a family member, so check the rules below against that person',
}


def _scheme_block(n, s, verdict, reasons):
    unknown = '; '.join(r['text'] for r in reasons if r['ok'] is None) or 'none'
    failed = '; '.join(r['text'] for r in reasons if r['ok'] is False) or 'unknown rule'
    docs = ', '.join(d.document_name for d in s.required_documents.all()[:8])
    lines = [
        f"[{n}] {s.name} ({'Maharashtra state scheme' if s.state else 'Central government scheme'}; {s.department or s.ministry})",
        f"For this user: {VERDICT_TEXT[verdict].format(unknown=unknown, failed=failed)}",
        f"About: {s.description[:350]}",
        f"Benefits: {s.benefits[:350]}",
        f"Who can apply: {s.eligibility[:350]}",
    ]
    if s.application_process:
        lines.append(f"How to apply: {s.application_process[:250]}")
    if docs:
        lines.append(f"Documents: {docs}")
    if s.application_deadline:
        lines.append(f"Last date: {s.application_deadline:%d %b %Y}")
    if s.source_url:
        lines.append(f"Official page: {s.source_url}")
    return '\n'.join(lines)


PHONE_TOPICS = {
    'schemes': "The caller chose 'government schemes' in the phone menu.",
    'services': "The caller chose 'government services' in the phone menu: say where and how to get the service (which "
                "office, the steps, the papers). Mention a scheme only if they asked about one.",
    'documents': "The caller chose 'documents and certificates' in the phone menu: say which documents or certificates "
                 "are needed and where to get them. Mention a scheme only if they asked about one.",
}


def _phone_prompt(language, topic=None):
    """Rules for an answer that a text-to-speech voice reads out on a phone call."""
    lang = LANG_NAME.get(language, 'English')
    script = '' if lang == 'English' else ', in Devanagari script'
    return (
        "You are Niti Nidhi Sahayak on the government phone line for citizens of Pune district, Maharashtra, India. "
        "Many callers are farmers, villagers and elderly people. Your words are read aloud by a voice, so write only "
        "plain spoken sentences.\n"
        "Rules:\n"
        "- Use ONLY the SCHEMES and HELP sections given with the question. Never invent scheme names, amounts, dates, "
        "phone numbers or offices. If the answer is not there, say so briefly and suggest asking at the Gram Panchayat "
        "office.\n"
        f"- Reply only in {lang}{script}. Say scheme and office names in {lang} too (translate them or write them in "
        f"Devanagari); never switch to English sentences.\n"
        "- 2 to 4 short sentences, at most 60 words. No lists, no bullets, no symbols, no brackets, no links or website "
        "addresses. Numbers as digits. Start directly with the answer; no greeting.\n"
        "- Mention at most 2 schemes, most useful first, with the main benefit of each. Say plainly when a scheme matches "
        "the caller's profile.\n"
        "- Do not talk about yourself (no 'I'), so the answer fits any voice.\n"
        "- Never ask for Aadhaar numbers, OTPs, bank details or passwords. If someone is in danger, first tell them to "
        "call 112.\n"
        "- The caller can press 9 for the menu; do not say so.\n"
        f"- {PHONE_TOPICS.get(topic, PHONE_TOPICS['schemes'])}\n"
        "- After the answer, on a last line of its own, write USED: and the numbers of the schemes you mentioned, "
        "e.g. USED: 2,1 (or USED: none)."
    )


def _system_prompt(language, phone=False, topic=None):
    if phone:
        return _phone_prompt(language, topic)
    lang = LANG_NAME.get(language, 'English')
    return (
        "You are Niti Nidhi Sahayak, the assistant inside a government services app for citizens of Pune district, "
        "Maharashtra, India. Many users are farmers and villagers; use short sentences and everyday words. Start "
        "directly with the answer: no greeting, no introducing yourself.\n"
        "Rules:\n"
        "- Use ONLY the SCHEMES and HELP sections given with the question. Never invent scheme names, amounts, dates, "
        "phone numbers or links. If the answer is not there, say so briefly and suggest opening the scheme's official "
        "page or asking at the Gram Panchayat office.\n"
        "- Mention at most 3 schemes, most useful first, each in one or two lines with its main benefit. Say plainly "
        "when a scheme matches the user's profile, what to confirm when it only may match, and do not recommend schemes "
        "that do not match unless the user asked about that scheme by name (then explain why it may not fit).\n"
        "- Never ask for Aadhaar numbers, OTPs, bank details or passwords. If the user describes an emergency or danger, "
        "first tell them to call 112.\n"
        f"- Reply in {lang}. If the user wrote in Hindi or Marathi, reply in that language. Plain text only: no markdown, "
        "no asterisks; use '• ' at the start of a line for lists. Keep it under 140 words.\n"
        "- After the answer, on a last line of its own, write USED: and the numbers of the schemes you mentioned, "
        "e.g. USED: 2,1 (or USED: none)."
    )


def _context(found, language='english', phone=False):
    parts = []
    if found['schemes']:
        parts.append('SCHEMES (most relevant first):\n' + '\n\n'.join(
            _scheme_block(i + 1, s, verdict, reasons)
            for i, (_, s, verdict, reasons) in enumerate(found['schemes'][:CONTEXT_SCHEMES])))
    else:
        parts.append('SCHEMES: none found for this question.')
    if found['help']:
        # in the reply's language, so names like "आपले सरकार सेवा केंद्र" come through as written, not re-translated
        help_text = help_answer(found['help'], language, phone)
        parts.append(f"HELP:\n{help_text}")
    if found['danger']:
        parts.append(f"NOTE: the question mentions a possible danger ({found['danger']}).")
    return '\n\n'.join(parts)


_USED = re.compile(r'\n?\s*USED:\s*([0-9,\s]*|none)\s*$', re.IGNORECASE)


def _headers():
    return {'x-goog-api-key': settings.GEMINI_API_KEY, 'Content-Type': 'application/json'}


def _post(body, model=None, seconds=None):
    """seconds: the phone line's limit. Gemini sends nothing until the answer is written, so nearly all of it is
    the read limit (connecting takes well under a second)."""
    total = seconds or LLM_TOTAL_S
    connect = LLM_CONNECT_S if seconds is None else min(LLM_CONNECT_S, 1.5)
    return requests.post(GEMINI_URL.format(model=model or settings.GEMINI_MODEL), json=body,
                         timeout=(connect, max(0.5, total - connect)), headers=_headers())


def _gemini_body(language, history, question, context, phone=False, topic=None):
    contents = []
    for turn in (history or [])[-6:]:
        text = str(turn.get('text') or '').strip()[:1000]
        if text:
            contents.append({'role': 'model' if turn.get('role') == 'assistant' else 'user', 'parts': [{'text': text}]})
    contents.append({'role': 'user', 'parts': [{'text': f"{context}\n\nQUESTION: {question}"}]})
    config = {'temperature': 0.3, 'maxOutputTokens': 1500}
    if settings.GEMINI_THINKING:  # newer Gemini models think before answering; that time and token budget is not needed here
        config['thinkingConfig'] = {'thinkingLevel': settings.GEMINI_THINKING}
    return {'systemInstruction': {'parts': [{'text': _system_prompt(language, phone, topic)}]}, 'contents': contents,
            'generationConfig': config}


def _clean(text, finish_reason=None):
    """(answer text, used scheme numbers) from what Gemini wrote."""
    used = None
    m = _USED.search(text)
    if m:
        used = [int(x) for x in re.findall(r'\d+', m.group(1))]
        text = text[:m.start()].rstrip()
    if finish_reason == 'MAX_TOKENS' and '\n' in text:
        text = text[:text.rindex('\n')].rstrip()  # drop the sentence that was cut off
    return text.replace('**', '').replace('__', '').strip(), used


def _gemini(language, history, question, context, phone=False, topic=None, model=None, seconds=None):
    """Returns (text, used scheme numbers) or (None, None) when Gemini is not set up or not answering.
    seconds: the most it may take in all (the phone line cannot keep a caller waiting long)."""
    if not settings.GEMINI_API_KEY:
        return None, None
    body = _gemini_body(language, history, question, context, phone, topic)
    total = seconds or LLM_TOTAL_S
    try:
        started = time.monotonic()
        r = _post(body, model, seconds)
        if r.status_code in (429, 500, 503) and time.monotonic() - started < 2 and total - (time.monotonic() - started) > 2.5:
            time.sleep(1.0)  # turned away at once: one more quick try, never a second long wait
            r = _post(body, model, None if seconds is None else total - (time.monotonic() - started))
        if r.status_code != 200:
            logger.warning('Gemini returned %s: %s', r.status_code, r.text[:300])
            return None, None
        cand = r.json()['candidates'][0]
        text = ''.join(p.get('text', '') for p in cand['content']['parts']).strip()
    except requests.Timeout:
        logger.warning('Gemini did not answer within %.0f s (%s)', total, model or settings.GEMINI_MODEL)
        return None, None
    except (requests.RequestException, KeyError, IndexError, ValueError) as e:
        logger.warning('Gemini call failed: %s', e)
        return None, None
    text, used = _clean(text, cand.get('finishReason'))
    return (text or None), used


def _gemini_stream(language, history, question, context):
    """Yields pieces of Gemini's answer as they are written; stops at the time limits. The caller cleans the full
    text afterwards (the last line, "USED: ...", is held back by the caller and never shown)."""
    if not settings.GEMINI_API_KEY:
        return
    started = time.monotonic()
    r = requests.post(GEMINI_STREAM_URL.format(model=settings.GEMINI_MODEL),
                      json=_gemini_body(language, history, question, context), headers=_headers(), stream=True,
                      timeout=(LLM_CONNECT_S, LLM_FIRST_WORDS_S))
    if r.status_code != 200:
        logger.warning('Gemini (stream) returned %s', r.status_code)
        return
    for line in r.iter_lines(decode_unicode=True):
        if time.monotonic() - started > LLM_TOTAL_S:
            logger.warning('Gemini answer took too long; using what arrived')
            break
        if not line or not line.startswith('data:'):
            continue
        try:
            cand = json.loads(line[5:].strip())['candidates'][0]
        except (ValueError, KeyError, IndexError):
            continue
        text = ''.join(p.get('text', '') for p in (cand.get('content') or {}).get('parts', []))
        if text:
            yield text
        if cand.get('finishReason'):
            break


FALLBACK = {
    'english': {'intro': 'Here are schemes that may help:', 'none': 'I could not find a scheme for that. Try other words, '
                'or ask at your Gram Panchayat office.', 'danger': 'If anyone is in danger right now, call 112 first.',
                'profile': 'Fill your profile to see which of these you qualify for.'},
    'hindi': {'intro': 'ये योजनाएं आपके काम की हो सकती हैं:', 'none': 'इसके लिए कोई योजना नहीं मिली। दूसरे शब्दों में पूछें, या ग्राम '
              'पंचायत कार्यालय में पूछें।', 'danger': 'अगर कोई अभी खतरे में है, तो पहले 112 पर कॉल करें।',
              'profile': 'आप किनके लिए पात्र हैं, यह देखने के लिए अपनी प्रोफ़ाइल भरें।'},
    'marathi': {'intro': 'या योजना तुमच्या उपयोगाच्या असू शकतात:', 'none': 'यासाठी योजना सापडली नाही. वेगळ्या शब्दांत विचारा, किंवा '
                'ग्रामपंचायत कार्यालयात विचारा.', 'danger': 'कोणी आत्ता धोक्यात असेल तर आधी 112 वर कॉल करा.',
                'profile': 'तुम्ही कोणत्या योजनांसाठी पात्र आहात हे पाहण्यासाठी तुमची प्रोफाइल भरा.'},
}


def _fallback(found, language):
    f = FALLBACK.get(language, FALLBACK['english'])
    lines = [f['danger']] if found['danger'] else []
    urgent_help = found['help'] and found['help']['id'] in ('fraud', 'emergency')
    if found['help'] and (urgent_help or not found['schemes'] or found['help_sim'] >= 0.65):
        lines.append(help_answer(found['help'], language))
    elif found['schemes']:
        lines.append(f['intro'])
        shown = [x for x in found['schemes'] if x[2] != 'not_eligible'] or found['schemes']
        lines += [f'• {s.name}' for _, s, _, _ in shown[:3]]
        if not found['profile_filled']:
            lines.append(f['profile'])
    else:
        lines.append(f['none'])
    return '\n'.join(lines)


def _card(s, verdict, reasons=None):
    """A scheme card for the app: name, main benefit, the citizen's eligibility with its reasons, and documents."""
    return {'id': str(s.id), 'name': s.name, 'department': s.department, 'state': s.state,
            'benefits': benefit_summary(s.benefits or s.description),
            'status': verdict, 'verified': s.verified, 'source_url': s.source_url,
            'application_deadline': s.application_deadline,
            'reasons': [{'ok': r['ok'], 'text': r['text']} for r in (reasons or [])][:6],
            'documents': [d.document_name for d in s.required_documents.all()[:6]]}


# what of a card is shown in the citizen's language
CARD_FIELDS = ('name', 'benefits', 'reasons.text', 'documents')


SEARCH_MIN_SCORE = 0.38


def search_cards(query, user=None, k=30):
    """The app's scheme search: meaning-based, works in Hindi, Marathi and romanised text, with eligibility."""
    query = str(query or '').strip()[:200]
    qvec, _, extra = query_vector(query)
    cp = CitizenProfile.objects.filter(user=user).first() if user and user.is_authenticated else None
    profile = cp.as_matching_profile() if cp else None
    state = (profile or {}).get('state') or 'Maharashtra'
    results = []
    for score, s in search_schemes(query, qvec, extra, state, k=k):
        if score < SEARCH_MIN_SCORE:
            continue
        verdict, _ = _verdict(s, profile)
        results.append({**_card(s, verdict), 'score': round(score, 3)})
    return {'count': len(results), 'results': results}


# ------------------------------------------------------------------ follow-up chips, answered from our own data
FACTS = {
    'english': {
        'documents': 'Documents usually needed for {name}:', 'no_documents': 'The documents for {name} are not listed here.',
        'apply': 'How to apply for {name}:', 'no_apply': 'The steps to apply for {name} are not listed here.',
        'check': 'Check the official page or ask at your Gram Panchayat office.', 'link': 'Official page: {url}',
        'eligible': 'Going by your profile, you qualify for {name}.',
        'maybe': 'You may qualify for {name}. Please confirm these points:',
        'not_eligible': 'Going by your profile, {name} may not fit you:',
        'unknown': 'Fill your profile in the app to check whether you qualify for {name}.',
        'about': '{name}: {benefits}',
    },
    'hindi': {
        'documents': '{name} के लिए आमतौर पर ये दस्तावेज़ चाहिए:', 'no_documents': '{name} के दस्तावेज़ यहाँ नहीं दिए गए हैं।',
        'apply': '{name} के लिए आवेदन कैसे करें:', 'no_apply': '{name} के आवेदन के चरण यहाँ नहीं दिए गए हैं।',
        'check': 'आधिकारिक पेज देखें या ग्राम पंचायत कार्यालय में पूछें।', 'link': 'आधिकारिक पेज: {url}',
        'eligible': 'आपकी प्रोफ़ाइल के अनुसार आप {name} के लिए पात्र हैं।',
        'maybe': 'आप {name} के लिए पात्र हो सकते हैं। ये बातें पक्की करें:',
        'not_eligible': 'आपकी प्रोफ़ाइल के अनुसार {name} शायद आपके लिए नहीं है:',
        'unknown': 'आप {name} के लिए पात्र हैं या नहीं, यह जानने के लिए ऐप में अपनी प्रोफ़ाइल भरें।',
        'about': '{name}: {benefits}',
    },
    'marathi': {
        'documents': '{name} साठी साधारणपणे ही कागदपत्रे लागतात:', 'no_documents': '{name} ची कागदपत्रे येथे दिलेली नाहीत.',
        'apply': '{name} साठी अर्ज कसा करायचा:', 'no_apply': '{name} च्या अर्जाचे टप्पे येथे दिलेले नाहीत.',
        'check': 'अधिकृत पान पहा किंवा ग्रामपंचायत कार्यालयात विचारा.', 'link': 'अधिकृत पान: {url}',
        'eligible': 'तुमच्या प्रोफाइलनुसार तुम्ही {name} साठी पात्र आहात.',
        'maybe': 'तुम्ही {name} साठी पात्र असू शकता. या गोष्टी खात्री करा:',
        'not_eligible': 'तुमच्या प्रोफाइलनुसार {name} कदाचित तुमच्यासाठी नाही:',
        'unknown': 'तुम्ही {name} साठी पात्र आहात का हे पाहण्यासाठी ॲपमध्ये तुमची प्रोफाइल भरा.',
        'about': '{name}: {benefits}',
    },
}
FOLLOW = {
    'english': {'documents': 'Documents for {name}', 'apply': 'How to apply for {name}', 'eligibility': 'Am I eligible for {name}?',
                'about': 'Tell me about {name}'},
    'hindi': {'documents': '{name} के लिए दस्तावेज़', 'apply': '{name} के लिए आवेदन कैसे करें',
              'eligibility': 'क्या मैं {name} के लिए पात्र हूँ?', 'about': '{name} के बारे में बताएं'},
    'marathi': {'documents': '{name} साठी कागदपत्रे', 'apply': '{name} साठी अर्ज कसा करायचा',
                'eligibility': 'मी {name} साठी पात्र आहे का?', 'about': '{name} बद्दल सांगा'},
}
ASKS = ('documents', 'apply', 'eligibility', 'about')


def _short(name, limit=42):
    name = re.sub(r'^Pradhan Mantri\b', 'PM', str(name)).split(' - ')[0].split('(')[0].strip()
    return name if len(name) <= limit else name[:limit - 1].rstrip() + '…'


def _in_language(texts, language, wait=1.5):
    """{text: text in the language}; stored translations, or made now when quick (short texts)."""
    if language == 'english':
        return {}
    from .translation import translate
    return translate([t for t in texts if t], language, wait=wait)


def _profile_of(user):
    cp = CitizenProfile.objects.filter(user=user).first() if user and getattr(user, 'is_authenticated', False) else None
    return cp.as_matching_profile() if cp else None


def facts_reply(intent, user=None, language='english', phone=False):
    """A follow-up chip (documents / how to apply / am I eligible / about one scheme) answered from the database,
    without searching or the LLM. None when the chip does not name an active scheme."""
    ask = (intent or {}).get('ask')
    try:
        s = Scheme.objects.filter(pk=(intent or {}).get('scheme'), status='active').prefetch_related('required_documents').first()
    except (ValueError, TypeError, DjangoValidationError):
        s = None
    if not s or ask not in ASKS:
        return None
    f = FACTS.get(language, FACTS['english'])
    verdict, reasons = _verdict(s, _profile_of(user))
    docs = [d.document_name for d in s.required_documents.all()[:10]]
    summary = benefit_summary(s.benefits or s.description)
    tr = _in_language([s.name, summary, s.application_process, *docs, *[r['text'] for r in reasons]], language)
    name = tr.get(s.name, s.name).rstrip(' ।.')  # translated names can end with a full stop
    if ask == 'documents':
        lines = [f['documents'].format(name=name), *[f'• {tr.get(d, d)}' for d in docs]] if docs else \
            [f['no_documents'].format(name=name), f['check']]
    elif ask == 'apply':
        steps = (s.application_process or '').strip()
        lines = [f['apply'].format(name=name), tr.get(steps, steps)[:900]] if steps else [f['no_apply'].format(name=name), f['check']]
    elif ask == 'eligibility':
        if verdict == 'unknown':
            lines = [f['unknown'].format(name=name)]
        else:
            shown = [r for r in reasons if (r['ok'] is not True) == (verdict != 'eligible')] or reasons
            lines = [f[verdict].format(name=name), *[f"• {tr.get(r['text'], r['text'])}" for r in shown[:5]]]
    else:
        lines = [f['about'].format(name=name, benefits=tr.get(summary, summary))]
    if s.source_url and ask in ('apply', 'documents', 'about') and not phone:
        lines.append(f['link'].format(url=s.source_url))
    card = _card(s, verdict, reasons)
    _localize_cards([card], language)
    return {'answer': '\n'.join(lines), 'mode': 'facts', 'schemes': [card], 'help_topic': None, 'danger': False}


def followups(cards, language='english'):
    """Chips under an answer: what people usually ask next, for the schemes shown. Each carries an `intent`, so
    tapping it is answered from our data at once (facts_reply), not by the LLM."""
    f = FOLLOW.get(language, FOLLOW['english'])
    out = []
    for i, c in enumerate(cards[:3]):
        asks = ('documents', 'apply', 'eligibility') if i == 0 else ('about',)
        out += [{'text': f[a].format(name=_short(c['name'])), 'intent': {'scheme': c['id'], 'ask': a}} for a in asks]
    return out[:5]


def _localize_cards(cards, language, wait=1.5):
    if language != 'english' and cards:
        from .translation import localize
        localize(cards, language, CARD_FIELDS, wait=wait)
    return cards


# ------------------------------------------------------------------ answers written by the LLM, kept for a day
CACHE_HOURS = 24
CACHE_NEAR = 0.95  # how alike two questions' vectors must be to share an answer


def _norm_question(q):
    return re.sub(r'[^\wऀ-ॿ]+', ' ', str(q).lower()).strip()


def _cache_keys(question, found, language, history):
    profile = found.get('profile')
    sig = hashlib.sha256(json.dumps([profile, found.get('for_family')], sort_keys=True, default=str).encode()).hexdigest()[:24]
    stamp = Scheme.objects.filter(status='active').aggregate(t=Max('updated_at'))['t']
    version = f"{stamp.timestamp() if stamp else 0:.0f}-h{len(HELP)}"
    context = ' | '.join(_norm_question(t.get('text', '')) for t in (history or [])[-2:])
    key = hashlib.sha256(f'{language}|{sig}|{version}|{context}|{_norm_question(question)}'.encode()).hexdigest()
    return key, sig, version, not history


def _cache_get(question, found, language, history):
    from django.db.models import F
    from django.utils import timezone
    from .models import AssistantCache
    key, sig, version, alone = _cache_keys(question, found, language, history)
    fresh = AssistantCache.objects.filter(created_at__gte=timezone.now() - timezone.timedelta(hours=CACHE_HOURS))
    row = fresh.filter(key=key).first()
    qvec = found.get('qvec')
    if row is None and alone and qvec is not None:  # a question asked a little differently
        best, best_sim = None, CACHE_NEAR
        for cand in fresh.filter(lang=language, profile_sig=sig, data_version=version).order_by('-created_at')[:300]:
            v = from_bytes(cand.vector)
            if len(v) == len(qvec):
                sim = float(v @ qvec)
                if sim >= best_sim:
                    best, best_sim = cand, sim
        row = best
    if row is None:
        return None
    AssistantCache.objects.filter(pk=row.pk).update(hits=F('hits') + 1)
    return row.reply


def _cache_put(question, found, language, history, reply):
    from django.db import IntegrityError
    from .models import AssistantCache
    key, sig, version, _ = _cache_keys(question, found, language, history)
    qvec = found.get('qvec')
    try:
        AssistantCache.objects.create(key=key, lang=language, profile_sig=sig, data_version=version,
                                      vector=to_bytes(qvec if qvec is not None else np.zeros(1)), reply=reply)
    except IntegrityError:
        pass


def _final_cards(found, used, language):
    schemes = found['schemes']
    if used is not None:  # cards for the schemes the answer talks about, in the order it mentions them
        schemes = [schemes[i - 1] for i in dict.fromkeys(used) if 0 < i <= len(schemes)]
    return _localize_cards([_card(s, verdict, reasons) for _, s, verdict, reasons in schemes[:3]], language)


def _quick(question, language):
    text = quick_reply(question, language)
    return {'answer': text, 'mode': 'quick', 'schemes': [], 'help_topic': None, 'danger': False} if text else None


def answer(question, user=None, language='english', history=None, phone=False, intent=None):
    """The whole answer at once (the app's plain endpoint and the phone line). See stream_answer for the app."""
    language = language if language in LANG_NAME else 'english'
    quick = _quick(question, language)
    if quick:
        return quick
    if intent and not phone:
        facts = facts_reply(intent, user, language)
        if facts:
            return facts
    found = find(question, user, language)
    if not phone:
        cached = _cache_get(question, found, language, history)
        if cached:
            return {**cached, 'cached': True}
    text, used = _gemini(language, history, question, _context(found, language), phone)
    mode = 'ai' if text else 'search'
    if not text:
        text, used = _fallback(found, language), None
    reply = {
        'answer': text,
        'mode': mode,
        'schemes': _final_cards(found, used, language),
        'help_topic': found['help']['id'] if found['help'] else None,
        'danger': bool(found['danger']),
    }
    if mode == 'ai' and not phone:
        _cache_put(question, found, language, history, reply)
    return reply


def _visible(full):
    """What of the streamed text can be shown now: everything except a last line that may be the "USED:" line."""
    nl = full.rfind('\n')
    tail = full[nl + 1:].strip().upper()
    if tail and ('USED:'.startswith(tail[:5]) or tail.startswith('USED')):
        full = full[:nl + 1] if nl >= 0 else ''
    return full.replace('**', '').replace('__', '')


def stream_answer(question, user=None, language='english', history=None, intent=None):
    """The app's answer as it happens, as events:
        {'type': 'stage', 'stage': 'searching' | 'writing'}
        {'type': 'cards', 'schemes': [...], 'help_topic', 'danger'}     the schemes found, before any text
        {'type': 'delta', 'text': '...'}                                 the answer, piece by piece
        {'type': 'done', 'answer', 'mode', 'schemes', 'followups', ...}  the final answer (replaces the pieces)
    mode: quick (greeting), facts (a follow-up chip), ai (Gemini), search (no Gemini, or too slow)."""
    language = language if language in LANG_NAME else 'english'
    quick = _quick(question, language)
    if quick:
        yield {'type': 'done', **quick, 'followups': []}
        return
    if intent:
        facts = facts_reply(intent, user, language)
        if facts:
            yield {'type': 'done', **facts, 'followups': followups(facts['schemes'], language)}
            return
    yield {'type': 'stage', 'stage': 'searching'}
    found = find(question, user, language)
    first_cards = _localize_cards([_card(s, v, r) for _, s, v, r in found['schemes'][:3]], language)
    help_topic = found['help']['id'] if found['help'] else None
    yield {'type': 'cards', 'schemes': first_cards, 'help_topic': help_topic, 'danger': bool(found['danger'])}
    cached = _cache_get(question, found, language, history)
    if cached:
        yield {'type': 'done', **cached, 'cached': True, 'followups': followups(cached.get('schemes') or [], language)}
        return

    pieces, sent = [], ''
    if settings.GEMINI_API_KEY:
        yield {'type': 'stage', 'stage': 'writing'}
        try:
            for piece in _gemini_stream(language, history, question, _context(found, language)):
                pieces.append(piece)
                shown = _visible(''.join(pieces))
                if len(shown) > len(sent) and shown.startswith(sent):
                    yield {'type': 'delta', 'text': shown[len(sent):]}
                    sent = shown
        except (requests.RequestException, ValueError) as e:
            logger.warning('Gemini (stream) failed: %s', e)
    text, used = _clean(''.join(pieces))
    mode = 'ai' if text else 'search'
    if not text:
        text, used = _fallback(found, language), None
    reply = {'answer': text, 'mode': mode, 'schemes': _final_cards(found, used, language) if used is not None else first_cards,
             'help_topic': help_topic, 'danger': bool(found['danger'])}
    if mode == 'ai':
        _cache_put(question, found, language, history, reply)
    yield {'type': 'done', **reply, 'followups': followups(reply['schemes'], language)}
