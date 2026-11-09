"""The in-app assistant: answers questions about schemes and services, grounded in our own data.

1. Find the schemes that fit the question: multilingual embeddings (a Hindi or Marathi question finds English
   scheme text), plus a small bonus when words of the question appear in a scheme's name.
2. Check each one against the citizen's saved profile with the same rules the rest of the app uses.
3. Ask Gemini to answer using only those schemes and our help notes. Only scheme facts and the verdicts go to
   Gemini, never the citizen's profile, name or phone number.
4. Without a Gemini key, or if the call fails, answer from the search results alone (help note or scheme list).
"""
import hashlib
import logging
import re
import threading
import time

import numpy as np
import requests
from django.conf import settings
from django.db.models import Max, Q

from .assistant_help import HELP
from .ml import triage
from .ml.embeddings import embed, from_bytes, to_bytes
from .models import CitizenProfile, Scheme, SchemeVector
from .scheme_matching import benefit_summary, evaluate

logger = logging.getLogger(__name__)

LANG_NAME = {'english': 'English', 'hindi': 'Hindi', 'marathi': 'Marathi'}
TOP_SCHEMES = 5
HELP_MIN_SIM = 0.55
GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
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
    'pension': ['पेंशन', 'पेन्शन', 'निवृत्ती', 'pension'], 'old age senior citizen': ['वृद्ध', 'बुजुर्ग', 'ज्येष्ठ', 'म्हातार', 'budhape', 'bujurg'],
    'scholarship': ['छात्रवृत्ति', 'शिष्यवृत्ती', 'scholarship', 'chhatravrutti', 'shishyavrutti'],
    'student education': ['शिक्षा', 'शिक्षण', 'पढ़ाई', 'शाळा', 'कॉलेज', 'padhai', 'shikshan'],
    'house housing': ['घर', 'आवास', 'घरकुल', 'मकान', 'ghar', 'gharkul', 'makan'],
    'farmer agriculture': ['किसान', 'शेतकरी', 'खेती', 'शेती', 'kisan', 'shetkari', 'kheti', 'sheti'],
    'tractor farm machinery mechanization': ['ट्रैक्टर', 'ट्रॅक्टर', 'tractor', 'यंत्र', 'औजार'],
    'loan credit': ['कर्ज', 'ऋण', 'लोन', 'karj', 'loan'], 'pregnant maternity': ['गर्भवती', 'प्रसूती', 'प्रसव', 'garbhvati'],
    'widow': ['विधवा', 'vidhva'], 'disability disabled': ['दिव्यांग', 'अपंग', 'विकलांग', 'divyang', 'apang'],
    'girl daughter': ['बेटी', 'मुलगी', 'लड़की', 'मुली', 'beti', 'mulgi', 'ladki'], 'women': ['महिला', 'स्त्री', 'mahila'],
    'well irrigation': ['कुआं', 'विहीर', 'सिंचाई', 'सिंचन', 'kuan', 'vihir', 'sinchai'], 'seeds': ['बीज', 'बियाणे', 'beej', 'biyane'],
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
    ids, mat = _matrix()
    if not ids:
        return []
    sims = mat @ qvec
    row = {sid: i for i, sid in enumerate(ids)}
    words = _name_words(f'{query} {extra}')
    picked = list(np.argsort(-sims)[:150])
    # schemes named in the question (e.g. "PM Kisan") are candidates even if the meaning-search ranks them lower
    distinct = [w for w in words if len(w) >= 4 and w not in ('pradhan', 'mantri', 'yojana', 'scheme', 'national', 'maharashtra')]
    if distinct:
        named = Q()
        for w in distinct[:6]:
            named |= Q(name__icontains=w)
        picked += [row[sid] for sid in Scheme.objects.filter(named, status='active').values_list('id', flat=True)[:60] if sid in row]
    cand = Scheme.objects.filter(pk__in=[ids[i] for i in set(picked)])
    cand = cand.filter(Q(state='') | Q(state__iexact=state)) if state else cand.filter(state='')
    scored = []
    for s in cand.prefetch_related('required_documents'):
        name_words = _name_words(s.name)
        overlap = len(words & name_words)
        bonus = 0.3 * overlap / max(len(name_words), 1) if overlap else 0.0
        scored.append((float(sims[row[s.id]]) + bonus, s))
    scored.sort(key=lambda x: -x[0])
    return scored[:k]


def _verdict(scheme, profile):
    if not profile:
        return 'unknown', []
    verdict, reasons, _ = evaluate(scheme, profile)
    return verdict, reasons


def find(query, user=None, language='english'):
    """Search only: the schemes and help note for a question, with the citizen's eligibility for each scheme."""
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
    return {
        'schemes': schemes,
        'help': help_item if help_sim >= HELP_MIN_SIM else None,
        'help_sim': help_sim,
        'danger': triage.safety_reason(query),
        'profile_filled': bool(cp),
        'for_family': for_family,
    }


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
        f"About: {s.description[:500]}",
        f"Benefits: {s.benefits[:500]}",
        f"Who can apply: {s.eligibility[:500]}",
    ]
    if s.application_process:
        lines.append(f"How to apply: {s.application_process[:400]}")
    if docs:
        lines.append(f"Documents: {docs}")
    if s.application_deadline:
        lines.append(f"Last date: {s.application_deadline:%d %b %Y}")
    if s.source_url:
        lines.append(f"Official page: {s.source_url}")
    return '\n'.join(lines)


PHONE_RULES = ("\n- This answer is read aloud on a phone call: at most 70 words in plain spoken sentences, no lists, no "
               "symbols, no links, and numbers written the way they are said. The caller can press 9 for the menu.")


def _system_prompt(language, phone=False):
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
    ) + (PHONE_RULES if phone else '')


def _context(found, language='english'):
    parts = []
    if found['schemes']:
        parts.append('SCHEMES (most relevant first):\n' + '\n\n'.join(
            _scheme_block(i + 1, s, verdict, reasons) for i, (_, s, verdict, reasons) in enumerate(found['schemes'])))
    else:
        parts.append('SCHEMES: none found for this question.')
    if found['help']:
        # in the reply's language, so names like "आपले सरकार सेवा केंद्र" come through as written, not re-translated
        help_text = found['help']['a'].get(language) or found['help']['a']['english']
        parts.append(f"HELP:\n{help_text}")
    if found['danger']:
        parts.append(f"NOTE: the question mentions a possible danger ({found['danger']}).")
    return '\n\n'.join(parts)


_USED = re.compile(r'\n?\s*USED:\s*([0-9,\s]*|none)\s*$', re.IGNORECASE)


def _post(body):
    return requests.post(GEMINI_URL.format(model=settings.GEMINI_MODEL), json=body, timeout=20,
                         headers={'x-goog-api-key': settings.GEMINI_API_KEY, 'Content-Type': 'application/json'})


def _gemini(language, history, question, context, phone=False):
    """Returns (text, used scheme numbers) or (None, None) when Gemini is not set up or not answering."""
    if not settings.GEMINI_API_KEY:
        return None, None
    contents = []
    for turn in (history or [])[-6:]:
        text = str(turn.get('text') or '').strip()[:1000]
        if text:
            contents.append({'role': 'model' if turn.get('role') == 'assistant' else 'user', 'parts': [{'text': text}]})
    contents.append({'role': 'user', 'parts': [{'text': f"{context}\n\nQUESTION: {question}"}]})
    config = {'temperature': 0.3, 'maxOutputTokens': 1500}
    if settings.GEMINI_THINKING:  # newer Gemini models think before answering; that time and token budget is not needed here
        config['thinkingConfig'] = {'thinkingLevel': settings.GEMINI_THINKING}
    body = {'systemInstruction': {'parts': [{'text': _system_prompt(language, phone)}]}, 'contents': contents, 'generationConfig': config}
    try:
        started = time.monotonic()
        r = _post(body)
        if r.status_code in (429, 500, 503) and time.monotonic() - started < 8:
            time.sleep(1.5)  # busy for a moment: one more try
            r = _post(body)
        if r.status_code != 200:
            logger.warning('Gemini returned %s: %s', r.status_code, r.text[:300])
            return None, None
        cand = r.json()['candidates'][0]
        text = ''.join(p.get('text', '') for p in cand['content']['parts']).strip()
    except (requests.RequestException, KeyError, IndexError, ValueError) as e:
        logger.warning('Gemini call failed: %s', e)
        return None, None
    used = None
    m = _USED.search(text)
    if m:
        used = [int(x) for x in re.findall(r'\d+', m.group(1))]
        text = text[:m.start()].rstrip()
    if cand.get('finishReason') == 'MAX_TOKENS' and '\n' in text:
        text = text[:text.rindex('\n')].rstrip()  # drop the sentence that was cut off
    text = text.replace('**', '').replace('__', '').strip()
    return (text or None), used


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
        lines.append(found['help']['a'].get(language) or found['help']['a']['english'])
    elif found['schemes']:
        lines.append(f['intro'])
        shown = [x for x in found['schemes'] if x[2] != 'not_eligible'] or found['schemes']
        lines += [f'• {s.name}' for _, s, _, _ in shown[:3]]
        if not found['profile_filled']:
            lines.append(f['profile'])
    else:
        lines.append(f['none'])
    return '\n'.join(lines)


def _card(s, verdict):
    return {'id': str(s.id), 'name': s.name, 'department': s.department, 'state': s.state,
            'benefits': benefit_summary(s.benefits or s.description),
            'status': verdict, 'verified': s.verified, 'source_url': s.source_url,
            'application_deadline': s.application_deadline}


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


def answer(question, user=None, language='english', history=None, phone=False):
    language = language if language in LANG_NAME else 'english'
    found = find(question, user, language)
    text, used = _gemini(language, history, question, _context(found, language), phone)
    mode = 'ai' if text else 'search'
    if not text:
        text = _fallback(found, language)
    schemes = found['schemes']
    if used is not None:  # show cards for the schemes the answer talks about, in the order it mentions them
        schemes = [schemes[i - 1] for i in dict.fromkeys(used) if 0 < i <= len(schemes)]
    cards = [_card(s, verdict) for _, s, verdict, _ in schemes[:3]]
    return {
        'answer': text,
        'mode': mode,
        'schemes': cards,
        'help_topic': found['help']['id'] if found['help'] else None,
        'danger': bool(found['danger']),
    }
