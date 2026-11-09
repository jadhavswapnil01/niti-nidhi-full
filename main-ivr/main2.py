"""NitiNidhi phone line (IVR).

Someone dials your Twilio number -> Twilio asks this server what to do (POST /ivr/twiml). Menus are key presses;
the spoken parts (filing a complaint, asking about schemes, services and documents) run over Twilio
ConversationRelay on the websocket /ivr/ws. Complaints, complaint status and answers come from the NitiNidhi
backend (/api/ivr/...), which this server signs in to with IVR_API_KEY.

  Hindi (1):  welcome.mp3 -> menu.mp3 -> 1 schemes | 2 complaints (complaint_menu.mp3: 1 new, 2 status, 9 back)
                                         3 services | 4 documents | 9 repeat
  English (2): the same menus, spoken with <Say>.

Run:  env\\Scripts\\python.exe main2.py      settings: .env (copy .env.example), see README.md
The team's previous version is in previous/main2.py.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import sys
import time
from xml.sax.saxutils import escape, quoteattr

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, '.env'))
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('ivr')
logging.getLogger('httpx').setLevel(logging.WARNING)


# ---------------------------------------------------------------- settings (.env)
def _public(value):
    value = (value or '').strip().rstrip('/')
    if value and not value.startswith(('http://', 'https://')):
        value = 'https://' + value
    return value


PORT = int(os.getenv('PORT', '8081'))
PUBLIC_URL = _public(os.getenv('PUBLIC_URL') or os.getenv('NGROK_URL'))  # what Twilio sees, e.g. https://x.ngrok-free.app
_path = os.getenv('IVR_PATH', 'ivr').strip('/')
PREFIX = f'/{_path}' if _path else ''
BASE = PUBLIC_URL + PREFIX
WS_URL = re.sub(r'^http', 'ws', BASE) + '/ws'

BACKEND_URL = os.getenv('BACKEND_URL', 'http://localhost:8000').rstrip('/')
IVR_API_KEY = os.getenv('IVR_API_KEY', '')

GEMINI_API_KEY = os.getenv('GEMINI_API_KEY') or os.getenv('GOOGLE_API_KEY') or ''
GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-3.6-flash')
GEMINI_THINKING = os.getenv('GEMINI_THINKING', 'minimal')
GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'

TWILIO_ACCOUNT_SID = os.getenv('TWILIO_ACCOUNT_SID', '')
TWILIO_AUTH_TOKEN = os.getenv('TWILIO_AUTH_TOKEN', '')
TWILIO_PHONE_NUMBER = os.getenv('TWILIO_PHONE_NUMBER') or os.getenv('TWILIO_FROM_NUMBER') or ''
CHECK_SIGNATURE = os.getenv('TWILIO_CHECK_SIGNATURE', 'true').lower() != 'false'
SEND_SMS = os.getenv('SEND_SMS', 'true').lower() != 'false'

# voices: <Say> menus use Amazon Polly through Twilio; the conversation uses ConversationRelay's voice and recogniser
SAY_VOICE = os.getenv('SAY_VOICE', 'Polly.Aditi')
TTS_PROVIDER = os.getenv('TTS_PROVIDER', 'ElevenLabs')
TTS_VOICE = os.getenv('TTS_VOICE', 'FGY2WhTYpPnrIDTdsKH5')
TRANSCRIPTION_PROVIDER = os.getenv('TRANSCRIPTION_PROVIDER', 'Google')

SPEECH_PAUSE = float(os.getenv('SPEECH_PAUSE', '0.8'))  # wait this long after the caller stops before answering
MAX_COMPLAINT_TURNS = 5

if not PUBLIC_URL:
    raise SystemExit('PUBLIC_URL is not set in main-ivr/.env (your ngrok address, e.g. https://abc.ngrok-free.app)')

twilio_client = None
validator = None
if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
    from twilio.request_validator import RequestValidator
    from twilio.rest import Client
    twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    validator = RequestValidator(TWILIO_AUTH_TOKEN)

LOCALE = {'hi': 'hi-IN', 'en': 'en-IN'}
AUDIO = {'language': 'welcome.mp3', 'main': 'menu.mp3', 'complaint': 'complaint_menu.mp3'}
ACTIONS = {'language': '/language', 'main': '/main-menu', 'complaint': '/complaint-menu'}
CATEGORIES = ['water_supply', 'sanitation', 'electricity', 'roads', 'healthcare', 'education', 'agriculture',
              'public_safety', 'welfare_schemes', 'land_disputes']

# ---------------------------------------------------------------- words
TEXT = {
    'hi': {
        'invalid': 'गलत चुनाव। कृपया फिर से चुनिए।',
        'bye': 'धन्यवाद। नमस्ते।',
        'tech': 'माफ़ कीजिए, कुछ तकनीकी समस्या आई।',
        'complaint_hello': 'कृपया अपनी शिकायत बताइए। क्या समस्या है, और किस गाँव में है?',
        'schemes_hello': 'सरकारी योजनाओं के बारे में अपना सवाल पूछिए। जैसे, किसानों के लिए कौन सी योजना है? मेनू के लिए कभी भी 9 दबाइए।',
        'services_hello': 'सरकारी सेवाओं के बारे में पूछिए, जैसे प्रमाणपत्र या आवेदन कैसे करें। मेनू के लिए कभी भी 9 दबाइए।',
        'documents_hello': 'दस्तावेज़ों के बारे में पूछिए, जैसे आय प्रमाणपत्र या राशन कार्ड के लिए क्या चाहिए। मेनू के लिए कभी भी 9 दबाइए।',
        'moment': 'एक पल।',
        'ask_failed': 'माफ़ कीजिए, अभी जवाब नहीं मिल पाया। थोड़ी देर बाद फिर पूछिए, या 9 दबाकर मेनू पर जाइए।',
        'tell_more': 'कृपया समस्या थोड़ा और बताइए। क्या हुआ है और कब से?',
        'ask_place': 'यह समस्या किस गाँव या इलाके में है?',
        'filing': 'ठीक है, आपकी शिकायत दर्ज की जा रही है। एक पल रुकिए।',
        'filed': 'आपकी शिकायत दर्ज हो गई है। आपका शिकायत नंबर है: {ticket}। फिर से: {ticket}।',
        'filed_sms': 'यह नंबर एस एम एस से भी भेजा गया है।',
        'file_failed': 'माफ़ कीजिए, अभी शिकायत दर्ज नहीं हो पाई। कृपया थोड़ी देर बाद फिर कॉल कीजिए।',
        'after': 'मुख्य मेनू के लिए 9 दबाइए, या कॉल काट दीजिए।',
        'status_none': 'इस नंबर से कोई शिकायत नहीं मिली।',
        'status_failed': 'माफ़ कीजिए, अभी आपकी शिकायत की स्थिति नहीं मिल पाई।',
        'status_line': 'शिकायत नंबर {ticket}, {category}: {status}।',
        'status_due': 'इसे {date} तक हल करने का लक्ष्य है।',
        'sms': 'Namaskar! Aapki shikayat darj ho gayi hai. Shikayat number: {ticket}. Sthiti janne ke liye isi number par '
               'call karein. - NitiNidhi',
    },
    'en': {
        'invalid': 'That is not one of the options. Please choose again.',
        'bye': 'Thank you. Goodbye.',
        'tech': 'Sorry, something went wrong.',
        'complaint_hello': 'Please tell me your complaint. What is the problem, and in which village?',
        'schemes_hello': 'Ask your question about government schemes. For example, which schemes are there for farmers? '
                         'Press 9 at any time for the menu.',
        'services_hello': 'Ask about government services, like how to apply for a certificate. Press 9 at any time for the menu.',
        'documents_hello': 'Ask about documents, like what you need for an income certificate or a ration card. '
                           'Press 9 at any time for the menu.',
        'moment': 'One moment.',
        'ask_failed': 'Sorry, I could not get an answer right now. Please ask again in a little while, or press 9 for the menu.',
        'tell_more': 'Please tell me a little more. What happened, and since when?',
        'ask_place': 'In which village or area is this problem?',
        'filing': 'Thank you. Your complaint is being registered. Please wait a moment.',
        'filed': 'Your complaint is registered. Your complaint number is: {ticket}. Once more: {ticket}.',
        'filed_sms': 'We have also sent this number by SMS.',
        'file_failed': 'Sorry, the complaint could not be registered right now. Please call again in a little while.',
        'after': 'Press 9 for the main menu, or hang up.',
        'status_none': 'No complaints were found for this phone number.',
        'status_failed': 'Sorry, the status of your complaints is not available right now.',
        'status_line': 'Complaint number {ticket}, {category}: {status}.',
        'status_due': 'It should be resolved by {date}.',
        'sms': 'Hello! Your complaint is registered. Complaint number: {ticket}. Call this number again to hear its '
               'status. - NitiNidhi',
        # English menus are spoken (the recordings are in Hindi)
        'main_menu': 'Press 1 for government schemes. Press 2 to file a complaint or check its status. '
                     'Press 3 for government services. Press 4 for documents and certificates. Press 9 to hear this again.',
        'complaint_menu': 'Press 1 to file a new complaint. Press 2 to hear the status of your complaints. '
                          'Press 9 to go back.',
    },
}
CATEGORY_NAMES = {
    'hi': {'water_supply': 'पानी', 'sanitation': 'सफ़ाई', 'electricity': 'बिजली', 'roads': 'सड़क', 'healthcare': 'स्वास्थ्य',
           'education': 'शिक्षा', 'agriculture': 'खेती', 'public_safety': 'सुरक्षा', 'welfare_schemes': 'सरकारी योजना',
           'land_disputes': 'ज़मीन'},
    'en': {'water_supply': 'water supply', 'sanitation': 'sanitation', 'electricity': 'electricity', 'roads': 'roads',
           'healthcare': 'health', 'education': 'education', 'agriculture': 'farming', 'public_safety': 'safety',
           'welfare_schemes': 'welfare schemes', 'land_disputes': 'land'},
}
STATUS_NAMES = {
    'hi': {'pending': 'दर्ज है, काम शुरू होना बाकी है', 'in_progress': 'इस पर काम चल रहा है',
           'escalated': 'इसे ज़िला परिषद को भेजा गया है', 'resolved': 'यह हल हो गई है'},
    'en': {'pending': 'registered, work has not started yet', 'in_progress': 'work is in progress',
           'escalated': 'it has been sent to the Zilla Parishad', 'resolved': 'it has been resolved'},
}
MONTHS = {'hi': ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई', 'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर'],
          'en': ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
                 'November', 'December']}

COMPLAINT_PROMPT = """You help a caller file a complaint with their Gram Panchayat or the Zilla Parishad on the NitiNidhi
government phone line (Pune district, Maharashtra, India). The caller has already been asked to describe the problem.
Reply in {language}. Everything you say is read aloud on the phone: one or two short, simple sentences, no lists, no symbols.

You need: (1) what the problem is, (2) the village, town or area where it is. Ask for one missing thing at a time and
ask at most 2 questions in total; if the problem is clear but the details are thin, you may ask once since when it has
been happening. Never ask for Aadhaar, bank details, OTPs or passwords. If someone is in danger, tell them to call 112 first.

As soon as you know the problem and the place, reply with exactly one line and nothing else:
COMPLAINT_READY|<category>|<short title>|<description>|<village or area>

<category> must be exactly one of: water_supply, sanitation, electricity, roads, healthcare, education, agriculture,
public_safety, welfare_schemes, land_disputes
- drinking or household water, its supply or quality -> water_supply
- waste, cleanliness, drains, toilets -> sanitation
- power cuts, current, street lights -> electricity
- roads, bridges, paths, buildings and other structures -> roads
- doctors, hospitals, medicines, health centres -> healthcare
- schools, teachers, children's learning -> education
- farming, crops, irrigation, animals -> agriculture
- crime, threats, safety -> public_safety
- government benefits, pensions, ration, subsidies, scholarships -> welfare_schemes
- land ownership, boundaries, land records -> land_disputes
Write the title (under 10 words) and the description (1 to 3 sentences with every detail the caller gave) in the
caller's language. Write the village or area as the caller said it."""


def t(lang, key, **kw):
    text = TEXT.get(lang, TEXT['hi']).get(key) or TEXT['hi'][key]
    return text.format(**kw) if kw else text


def spoken_ticket(ticket, lang):
    """GP-2026-012 -> "G P, 2026, 0 1 2" so it is read out letter by letter."""
    prefix, _, rest = str(ticket).partition('-')
    year, _, num = rest.partition('-')
    letters = {'hi': {'G': 'जी', 'P': 'पी', 'Z': 'ज़ेड'}}.get(lang, {})
    head = ' '.join(letters.get(ch, ch) for ch in prefix)
    return ', '.join(x for x in [head, year, ' '.join(num)] if x) or str(ticket)


def spoken_date(iso, lang):
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', str(iso or ''))
    if not m:
        return ''
    return f'{int(m.group(3))} {MONTHS[lang][int(m.group(2)) - 1]}'


def for_speech(text, limit=700):
    text = re.sub(r'https?://\S+', ' ', str(text or ''))
    text = re.sub(r'[•*#_`>|]+', ' ', text)
    text = ' '.join(text.split())
    return text[:limit]


# ---------------------------------------------------------------- calls in progress
CALLS = {}  # CallSid -> {'phone', 'lang', 'at', 'filed'}


def remember(params, **extra):
    sid = params.get('CallSid', '')
    if not sid:
        return {}
    call = CALLS.setdefault(sid, {'phone': '', 'lang': 'hi', 'at': time.time()})
    # an outbound test call (call_me.py) rings the citizen: their number is "To", not "From"
    phone = params.get('To') if str(params.get('Direction', '')).startswith('outbound') else params.get('From')
    if phone:
        call['phone'] = phone
    call.update(extra)
    call['at'] = time.time()
    for old in [k for k, v in CALLS.items() if time.time() - v['at'] > 3 * 3600]:
        CALLS.pop(old, None)
    return call


def relay_token(call_sid):
    """Proves a websocket was opened from TwiML this server gave out (sent back as a ConversationRelay Parameter)."""
    secret = (TWILIO_AUTH_TOKEN or IVR_API_KEY or 'nitinidhi').encode()
    return hmac.new(secret, call_sid.encode(), hashlib.sha256).hexdigest()[:32]


# ---------------------------------------------------------------- talking to others
async def backend(method, path, **kw):
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            r = await client.request(method, BACKEND_URL + path, headers={'X-IVR-Key': IVR_API_KEY}, **kw)
        if r.status_code >= 400:
            log.warning('backend %s %s -> %s %s', method, path, r.status_code, r.text[:300])
            return None
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning('backend %s %s failed: %s', method, path, e)
        return None


async def gemini(system, turns):
    """One Gemini reply for a conversation [{role: user|assistant, text}], or None when unavailable."""
    if not GEMINI_API_KEY:
        return None
    config = {'temperature': 0.3, 'maxOutputTokens': 500}
    if GEMINI_THINKING:
        config['thinkingConfig'] = {'thinkingLevel': GEMINI_THINKING}
    body = {'systemInstruction': {'parts': [{'text': system}]}, 'generationConfig': config,
            'contents': [{'role': 'model' if x['role'] == 'assistant' else 'user', 'parts': [{'text': x['text']}]}
                         for x in turns]}
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(GEMINI_URL.format(model=GEMINI_MODEL), json=body,
                                  headers={'x-goog-api-key': GEMINI_API_KEY})
        if r.status_code != 200:
            log.warning('Gemini %s: %s', r.status_code, r.text[:300])
            return None
        parts = r.json()['candidates'][0]['content']['parts']
        return ''.join(p.get('text', '') for p in parts).strip() or None
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        log.warning('Gemini failed: %s', e)
        return None


async def send_sms(phone, text):
    if not (twilio_client and TWILIO_PHONE_NUMBER and SEND_SMS and phone):
        return False
    try:
        await asyncio.to_thread(twilio_client.messages.create, to=phone, from_=TWILIO_PHONE_NUMBER, body=text)
        return True
    except Exception as e:  # trial accounts can only text verified numbers
        log.warning('SMS to %s not sent: %s', phone, e)
        return False


# ---------------------------------------------------------------- TwiML
def twiml(*parts):
    xml = '<?xml version="1.0" encoding="UTF-8"?><Response>' + ''.join(parts) + '</Response>'
    return Response(content=xml, media_type='text/xml')


def say(text, lang):
    return f'<Say voice="{SAY_VOICE}" language="{LOCALE.get(lang, "hi-IN")}">{escape(text)}</Say>'


def menu(which, lang, tries=0):
    """Play a menu and wait for one key; after three silent tries say goodbye."""
    if tries >= 3:
        return say(t(lang, 'bye'), lang) + '<Hangup/>'
    action = ACTIONS[which]
    if which == 'language' or lang == 'hi':
        prompt = f'<Play>{BASE}/audio/{AUDIO[which]}</Play>'
    else:
        prompt = say(TEXT['en'][f'{which}_menu'], 'en')
    return (f'<Gather action="{BASE}{action}" method="POST" numDigits="1" timeout="6" input="dtmf">{prompt}</Gather>'
            f'<Redirect method="POST">{BASE}{action}?tries={tries + 1}</Redirect>')


def relay(call_sid, mode, lang):
    """Hand the call to ConversationRelay: Twilio turns speech into text, we answer in text, Twilio speaks it."""
    params = {'mode': mode, 'lang': lang, 'token': relay_token(call_sid)}
    inner = ''.join(f'<Parameter name="{k}" value="{escape(v)}"/>' for k, v in params.items())
    return (f'<Connect action="{BASE}/relay-done">'
            f'<ConversationRelay url="{WS_URL}" language="{LOCALE[lang]}" ttsProvider="{TTS_PROVIDER}" '
            f'voice="{TTS_VOICE}" transcriptionProvider="{TRANSCRIPTION_PROVIDER}" dtmfDetection="true" '
            f'interruptible="true" welcomeGreeting={quoteattr(t(lang, mode + "_hello"))}>{inner}</ConversationRelay>'
            '</Connect>')


async def twilio_params(request: Request):
    """The form Twilio posted, after checking it really came from Twilio (X-Twilio-Signature)."""
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    if CHECK_SIGNATURE and validator:
        url = PUBLIC_URL + request.url.path + (f'?{request.url.query}' if request.url.query else '')
        if not validator.validate(url, params, request.headers.get('X-Twilio-Signature', '')):
            log.warning('rejected a request with a bad Twilio signature for %s', url)
            raise HTTPException(status_code=403, detail='bad signature')
    return params


def tries_of(request):
    try:
        return int(request.query_params.get('tries', '0'))
    except ValueError:
        return 0


router = APIRouter(prefix=PREFIX)


@router.post('/twiml')
async def incoming_call(request: Request):
    params = await twilio_params(request)
    call = remember(params)
    log.info('call %s from %s', params.get('CallSid'), call.get('phone'))
    return twiml(menu('language', 'hi'))


# the old address (POST /ivr) still works as the Twilio webhook
for _alias in (['', '/'] if PREFIX else ['/']):
    router.add_api_route(_alias, incoming_call, methods=['POST'], include_in_schema=False)


@router.post('/language')
async def choose_language(request: Request):
    params = await twilio_params(request)
    digit = params.get('Digits')
    if digit in ('1', '2'):
        lang = 'hi' if digit == '1' else 'en'
        remember(params, lang=lang)
        return twiml(menu('main', lang))
    remember(params)
    if digit:
        return twiml(menu('language', 'hi'))
    return twiml(menu('language', 'hi', tries_of(request)))


@router.post('/main-menu')
async def main_menu(request: Request):
    params = await twilio_params(request)
    call = remember(params)
    lang, digit = call.get('lang', 'hi'), params.get('Digits')
    sid = params.get('CallSid', '')
    if digit == '1':
        return twiml(relay(sid, 'schemes', lang))
    if digit == '2':
        return twiml(menu('complaint', lang))
    if digit == '3':
        return twiml(relay(sid, 'services', lang))
    if digit == '4':
        return twiml(relay(sid, 'documents', lang))
    if digit == '9':
        return twiml(menu('main', lang))
    if digit:
        return twiml(say(t(lang, 'invalid'), lang), menu('main', lang))
    return twiml(menu('main', lang, tries_of(request)))


@router.post('/complaint-menu')
async def complaint_menu(request: Request):
    params = await twilio_params(request)
    call = remember(params)
    lang, digit = call.get('lang', 'hi'), params.get('Digits')
    if digit == '1':
        return twiml(relay(params.get('CallSid', ''), 'complaint', lang))
    if digit == '2':
        return twiml(say(await status_speech(call.get('phone'), lang), lang), menu('complaint', lang))
    if digit == '9':
        return twiml(menu('main', lang))
    if digit:
        return twiml(say(t(lang, 'invalid'), lang), menu('complaint', lang))
    return twiml(menu('complaint', lang, tries_of(request)))


async def status_speech(phone, lang):
    data = await backend('GET', '/api/ivr/status/', params={'phone': phone or ''})
    if data is None:
        return t(lang, 'status_failed')
    items = data.get('complaints') or []
    if not items:
        return t(lang, 'status_none')
    lines = []
    for c in items[:3]:
        lines.append(t(lang, 'status_line', ticket=spoken_ticket(c['ticket_number'], lang),
                       category=CATEGORY_NAMES[lang].get(c.get('category'), ''),
                       status=STATUS_NAMES[lang].get(c.get('status'), c.get('status', ''))))
        if c.get('status') in ('pending', 'in_progress', 'escalated') and spoken_date(c.get('due_at'), lang):
            lines.append(t(lang, 'status_due', date=spoken_date(c.get('due_at'), lang)))
    return ' '.join(lines)


@router.post('/relay-done')
async def relay_done(request: Request):
    """Twilio comes here when a ConversationRelay session ends (we sent "end", or something went wrong)."""
    params = await twilio_params(request)
    call = remember(params)
    try:
        data = json.loads(params.get('HandoffData') or '{}')
    except ValueError:
        data = {}
    lang = data.get('lang') or call.get('lang', 'hi')
    step = data.get('next')
    if step == 'filed':
        text = t(lang, 'filed', ticket=spoken_ticket(data.get('ticket', ''), lang))
        if data.get('sms'):
            text += ' ' + t(lang, 'filed_sms')
        return twiml(say(text, lang),
                     f'<Gather action="{BASE}/main-menu" method="POST" numDigits="1" timeout="6" input="dtmf">'
                     f'{say(t(lang, "after"), lang)}</Gather>', say(t(lang, 'bye'), lang), '<Hangup/>')
    if step == 'file_failed':
        return twiml(say(t(lang, 'file_failed'), lang), menu('main', lang))
    if step == 'main_menu':
        return twiml(menu('main', lang))
    if params.get('SessionStatus') not in (None, '', 'completed'):
        log.warning('relay ended: %s %s', params.get('SessionStatus'), params.get('ErrorMessage', ''))
    return twiml(say(t(lang, 'tech'), lang), menu('main', lang))


@router.get('/health')
async def health():
    reachable = await backend('GET', '/api/ivr/status/', params={'phone': ''}) is not None
    return JSONResponse({'ok': True, 'public_url': BASE, 'backend': reachable, 'gemini': bool(GEMINI_API_KEY),
                         'twilio': bool(twilio_client), 'signature_check': bool(CHECK_SIGNATURE and validator)})


# ---------------------------------------------------------------- the spoken conversation
def complaint_ready(reply):
    """Fields from a COMPLAINT_READY|category|title|description|place line, or None."""
    m = re.search(r'COMPLAINT_READY\|[^\n]*', reply or '')
    if not m:
        return None
    parts = [p.strip() for p in m.group(0).split('|')] + ['', '', '', '', '']
    _, category, title, description, place = parts[:5]
    if not description and not title:
        return None
    return {'category': category if category in CATEGORIES else '', 'title': title,
            'description': description or title, 'place': place}


class Conversation:
    def __init__(self, ws, call_sid, mode, lang, phone):
        self.ws, self.sid, self.mode, self.lang, self.phone = ws, call_sid, mode, lang, phone
        self.heard_parts, self.history, self.caller_said = [], [], []
        self.lock = asyncio.Lock()
        self.timer = None
        self.tasks = set()
        self.done = False
        self.scripted = not GEMINI_API_KEY  # without Gemini, the complaint is taken with fixed questions
        self.description = None

    # Twilio sends each thing the caller says; wait for a short pause so one sentence said in pieces is one turn
    def heard(self, text):
        text = (text or '').strip()
        if not text or self.done:
            return
        self.heard_parts.append(text)
        if self.timer:
            self.timer.cancel()
        self.timer = asyncio.get_running_loop().call_later(SPEECH_PAUSE, self._start)

    def _start(self):
        self.timer = None
        task = asyncio.create_task(self._turn())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _turn(self):
        async with self.lock:
            if not self.heard_parts or self.done:
                return
            text, self.heard_parts = ' '.join(self.heard_parts), []
            try:
                if self.mode == 'complaint':
                    await self.complaint_turn(text)
                else:
                    await self.ask_turn(text)
            except Exception:
                log.exception('turn failed on %s', self.sid)
                await self.say(t(self.lang, 'tech'))

    async def send(self, message):
        try:
            await self.ws.send_text(json.dumps(message, ensure_ascii=False))
        except Exception:  # the caller hung up
            pass

    async def say(self, text, last=True):
        await self.send({'type': 'text', 'token': text, 'last': last})

    async def end(self, **handoff):
        self.done = True
        handoff.setdefault('lang', self.lang)
        await self.send({'type': 'end', 'handoffData': json.dumps(handoff)})

    # ---- questions: Sahayak in the backend answers from the scheme database
    async def ask_turn(self, text):
        job = asyncio.create_task(backend('POST', '/api/ivr/ask/', json={
            'question': text, 'language': self.lang, 'phone': self.phone, 'history': self.history[-6:]}))
        try:
            result = await asyncio.wait_for(asyncio.shield(job), 1.5)
        except asyncio.TimeoutError:
            await self.say(t(self.lang, 'moment'), last=False)
            result = await job
        answer = for_speech((result or {}).get('answer'))
        if not answer:
            await self.say(t(self.lang, 'ask_failed'))
            return
        self.history += [{'role': 'user', 'text': text}, {'role': 'assistant', 'text': answer}]
        await self.say(answer)

    # ---- complaints: Gemini asks what is missing; without it, two fixed questions
    async def complaint_turn(self, text):
        self.caller_said.append(text)
        if not self.scripted:
            self.history.append({'role': 'user', 'text': text})
            language = 'Hindi (Devanagari script)' if self.lang == 'hi' else 'English'
            reply = await gemini(COMPLAINT_PROMPT.format(language=language), self.history)
            if reply is None:
                self.scripted = True  # Gemini is down or out of quota: carry on with fixed questions
                self.history.pop()
            else:
                ready = complaint_ready(reply)
                if ready:
                    await self.file(**ready)
                elif len(self.caller_said) >= MAX_COMPLAINT_TURNS:
                    await self.file(description=' '.join(self.caller_said))
                else:
                    reply = for_speech(reply)
                    self.history.append({'role': 'assistant', 'text': reply})
                    await self.say(reply)
                return
        if self.description is None:
            said = ' '.join(self.caller_said)
            if len(said) < 15 and len(self.caller_said) == 1:
                await self.say(t(self.lang, 'tell_more'))
                return
            self.description = said
            await self.say(t(self.lang, 'ask_place'))
            return
        await self.file(description=self.description, place=text)

    async def file(self, description, title='', category='', place=''):
        call = CALLS.setdefault(self.sid, {'phone': self.phone, 'lang': self.lang, 'at': time.time()})
        if call.get('filed'):  # never file the same call twice
            await self.end(next='filed', ticket=call['filed'], sms=call.get('sms', False))
            return
        self.done = True
        await self.say(t(self.lang, 'filing'))
        started = time.monotonic()
        result = await backend('POST', '/api/ivr/complaints/', json={
            'phone': self.phone, 'description': description, 'title': title, 'category': category,
            'place': place, 'language': self.lang})
        ticket = (result or {}).get('complaint_id')
        if not ticket:
            await asyncio.sleep(max(0.0, 3.0 - (time.monotonic() - started)))
            await self.end(next='file_failed')
            return
        call['filed'] = ticket
        log.info('complaint %s filed for %s (%s, %s)', ticket, self.phone, result.get('category'), result.get('place'))
        sms = await send_sms(self.phone, t(self.lang, 'sms', ticket=ticket))
        call['sms'] = sms
        await asyncio.sleep(max(0.0, 3.0 - (time.monotonic() - started)))  # let "one moment" finish playing
        await self.end(next='filed', ticket=ticket, sms=sms)


@router.websocket('/ws')
async def relay_socket(ws: WebSocket):
    await ws.accept()
    convo = None
    try:
        while True:
            message = json.loads(await ws.receive_text())
            kind = message.get('type')
            if kind == 'setup':
                sid = message.get('callSid', '')
                custom = message.get('customParameters') or {}
                if not sid or not hmac.compare_digest(str(custom.get('token', '')), relay_token(sid)):
                    log.warning('websocket refused: unknown call %s', sid)
                    await ws.close(code=1008)
                    return
                call = CALLS.get(sid, {})
                outbound = str(message.get('direction', '')).startswith('outbound')
                phone = call.get('phone') or (message.get('to') if outbound else message.get('from')) or ''
                mode = custom.get('mode') if custom.get('mode') in ('complaint', 'schemes', 'services', 'documents') else 'schemes'
                lang = custom.get('lang') if custom.get('lang') in LOCALE else call.get('lang', 'hi')
                convo = Conversation(ws, sid, mode, lang, phone)
                log.info('conversation %s started on %s (%s)', mode, sid, lang)
            elif kind == 'prompt' and convo:
                convo.heard(message.get('voicePrompt', ''))
            elif kind == 'dtmf' and convo and message.get('digit') in ('9', '0', '*', '#'):
                await convo.end(next='main_menu')
            elif kind == 'error':
                log.warning('ConversationRelay error: %s', message.get('description'))
    except WebSocketDisconnect:
        pass
    finally:
        if convo and convo.timer:  # the caller hung up mid-sentence: nothing more to answer
            convo.timer.cancel()
        if convo:
            log.info('conversation ended on %s', convo.sid)


app = FastAPI(title='NitiNidhi IVR')
app.include_router(router)
app.mount(f'{PREFIX}/audio', StaticFiles(directory=os.path.join(HERE, 'audio')), name='audio')


if __name__ == '__main__':
    print('\nNITINIDHI PHONE LINE')
    print(f'  Twilio "A call comes in" webhook: {BASE}/twiml  (HTTP POST)')
    print(f'  ConversationRelay websocket:      {WS_URL}')
    print(f'  Backend:                          {BACKEND_URL}  (key {"set" if IVR_API_KEY else "MISSING"})')
    print(f'  Gemini:                           {GEMINI_MODEL if GEMINI_API_KEY else "not set (fixed questions)"}')
    print(f'  Twilio:                           {"ready" if twilio_client else "not set (no SMS, no signature check)"}\n')
    uvicorn.run(app, host='0.0.0.0', port=PORT)
