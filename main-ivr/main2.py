"""NitiNidhi phone line (IVR).

Someone dials the Twilio number -> Twilio asks this server what to do (POST /ivr/twiml). Menus are key presses,
spoken with <Say>; the spoken parts (filing a complaint, questions about schemes, services and documents) run over
Twilio ConversationRelay on the websocket /ivr/ws. Complaints, their status and answers come from the NitiNidhi
backend (/api/ivr/...), which this server signs in to with IVR_API_KEY.

  first call:    welcome -> language: 1 Marathi | 2 Hindi | 3 English     (the choice is remembered for the next call;
  next calls:    welcome in that language, straight to the main menu        a registered citizen's app language too)

  main menu:     1 schemes | 2 complaints -> (1 new complaint, 2 status, 9 back) | 3 services | 4 documents
                 0 change language | 9 repeat
  conversation:  speak a question or the complaint; 9 or * = main menu, 0 = hear the last answer again

Every prompt is one Google Chirp3-HD voice per language (IVR_VOICE). A recording in audio/<lang>/<prompt>.mp3 is
played instead of the voice when it exists (see README.md for the list).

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
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('ivr')
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('twilio.http_client').setLevel(logging.WARNING)  # it logs every request with the account id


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

# 127.0.0.1 rather than localhost: on Windows localhost tries IPv6 first and each call to Django waited 2 seconds
BACKEND_URL = os.getenv('BACKEND_URL', 'http://127.0.0.1:8000').rstrip('/')
IVR_API_KEY = os.getenv('IVR_API_KEY', '')

TWILIO_ACCOUNT_SID = os.getenv('TWILIO_ACCOUNT_SID', '')
TWILIO_AUTH_TOKEN = os.getenv('TWILIO_AUTH_TOKEN', '')
TWILIO_PHONE_NUMBER = os.getenv('TWILIO_PHONE_NUMBER') or os.getenv('TWILIO_FROM_NUMBER') or ''
CHECK_SIGNATURE = os.getenv('TWILIO_CHECK_SIGNATURE', 'true').lower() != 'false'
SEND_SMS = os.getenv('SEND_SMS', 'true').lower() != 'false'

LANGS = ('mr', 'hi', 'en')
LOCALE = {'mr': 'mr-IN', 'hi': 'hi-IN', 'en': 'en-IN'}
LANG_KEY = {'1': 'mr', '2': 'hi', '3': 'en'}

# One voice for everything in a language: Google's Chirp3-HD voices exist for Marathi, Hindi and Indian English with
# the same names. Female: Aoede, Kore, Leda, Zephyr. Male: Charon, Fenrir, Orus, Puck. Each part can be overridden.
VOICE = os.getenv('IVR_VOICE', 'Aoede')
# speech recognition tested per language: Google "telephony" (Hindi, what the team used), Google "long" (Twilio's
# choice for Marathi), Deepgram nova-3 (Twilio's choice for Indian English)
_STT = {'hi': ('Google', 'telephony'), 'mr': ('Google', 'long'), 'en': ('Deepgram', 'nova-3-general')}
VOICES = {}
for _l in LANGS:
    _u = _l.upper()
    VOICES[_l] = {
        'say': os.getenv(f'SAY_VOICE_{_u}', f'Google.{LOCALE[_l]}-Chirp3-HD-{VOICE}'),
        'tts_provider': os.getenv(f'TTS_PROVIDER_{_u}', 'Google'),
        'tts_voice': os.getenv(f'TTS_VOICE_{_u}', f'{LOCALE[_l]}-Chirp3-HD-{VOICE}'),
        'stt_provider': os.getenv(f'STT_PROVIDER_{_u}', _STT[_l][0]),
        'stt_model': os.getenv(f'STT_MODEL_{_u}', _STT[_l][1]),
    }

SPEECH_PAUSE = float(os.getenv('SPEECH_PAUSE', '0.8'))  # wait this long after the caller stops before answering
COMPLAINT_PAUSE = float(os.getenv('COMPLAINT_PAUSE', '1.2'))  # people pause more while describing a problem
NUDGE_AFTER = float(os.getenv('NUDGE_AFTER', '8'))  # silence after we finish speaking before asking again
ASK_TIMEOUT = float(os.getenv('ASK_TIMEOUT', '14'))
MAX_NUDGES = 2
AUDIO_DIR = os.path.join(HERE, 'audio')
CALLERS_FILE = os.path.join(HERE, 'data', 'callers.json')

if not PUBLIC_URL:
    raise SystemExit('PUBLIC_URL is not set in main-ivr/.env (your ngrok address, e.g. https://abc.ngrok-free.app)')

twilio_client = None
validator = None
if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
    from twilio.request_validator import RequestValidator
    from twilio.rest import Client
    twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    validator = RequestValidator(TWILIO_AUTH_TOKEN)

ACTIONS = {'language': '/language', 'main': '/main-menu', 'complaint': '/complaint-menu', 'after': '/after-filing'}
MODES = ('complaint', 'schemes', 'services', 'documents')

# ---------------------------------------------------------------- words
# No sentence says "I" with a gendered verb (Hindi "बता सकती हूँ" / "बता सकता हूँ"), so any voice fits.
TEXT = {
    'mr': {
        'welcome': 'नमस्कार! नीती निधी मध्ये आपले स्वागत आहे.',
        'welcome_back': 'नमस्कार{name}! नीती निधी मध्ये आपले स्वागत आहे.',
        'choose': 'मराठीसाठी 1 दाबा.',
        'main_menu': 'सरकारी योजनांसाठी 1 दाबा. तक्रार नोंदवण्यासाठी किंवा तिची स्थिती जाणून घेण्यासाठी 2 दाबा. सरकारी सेवांच्या '
                     'माहितीसाठी 3 दाबा. कागदपत्रे आणि दाखल्यांच्या माहितीसाठी 4 दाबा. भाषा बदलण्यासाठी 0 दाबा. हा मेनू पुन्हा '
                     'ऐकण्यासाठी 9 दाबा.',
        'complaint_menu': 'नवीन तक्रार नोंदवण्यासाठी 1 दाबा. तुमच्या तक्रारीची स्थिती ऐकण्यासाठी 2 दाबा. मुख्य मेनूसाठी 9 दाबा.',
        'invalid': 'हा पर्याय उपलब्ध नाही. कृपया पुन्हा निवडा.',
        'no_input': 'कोणतेही बटण दाबले नाही.',
        'bye': 'नीती निधीला कॉल केल्याबद्दल धन्यवाद. नमस्कार.',
        'tech': 'माफ करा, काहीतरी तांत्रिक अडचण आली.',
        'voice_down': 'माफ करा, बोलून माहिती देण्याची सुविधा सध्या चालू नाही. कृपया थोड्या वेळाने पुन्हा कॉल करा.',
        'schemes_hello': 'सरकारी योजनांबद्दल तुमचा प्रश्न विचारा. उदाहरणार्थ, शेतकऱ्यांसाठी कोणती योजना आहे? मुख्य मेनूसाठी '
                         'कधीही 9 दाबा.',
        'services_hello': 'सरकारी सेवांबद्दल विचारा. उदाहरणार्थ, रेशन कार्ड कसे काढायचे, किंवा सातबारा उतारा कुठे मिळेल? मुख्य '
                          'मेनूसाठी कधीही 9 दाबा.',
        'documents_hello': 'कागदपत्रे आणि दाखल्यांबद्दल विचारा. उदाहरणार्थ, उत्पन्नाच्या दाखल्यासाठी काय लागते, किंवा जन्म दाखला '
                           'कुठे मिळेल? मुख्य मेनूसाठी कधीही 9 दाबा.',
        'complaint_hello': 'कृपया तुमची समस्या सांगा. काय समस्या आहे, आणि कोणत्या गावात आहे?',
        'moment': 'एक क्षण थांबा.',
        'still': 'माहिती येत आहे, कृपया थांबा.',
        'ask_failed': 'माफ करा, आत्ता उत्तर मिळाले नाही. कृपया पुन्हा विचारा, किंवा मुख्य मेनूसाठी 9 दाबा.',
        'not_heard': 'माफ करा, नीट ऐकू आले नाही. कृपया पुन्हा बोला.',
        'anything_else': 'तुम्हाला आणखी काही विचारायचे आहे का? विचारा, किंवा मुख्य मेनूसाठी 9 दाबा.',
        'to_menu': 'ठीक आहे, मुख्य मेनूवर नेत आहोत.',
        'to_complaint': 'ठीक आहे, तुमची तक्रार नोंदवूया.',
        'tell_more': 'कृपया समस्या थोडी अधिक सविस्तर सांगा. काय झाले आहे, आणि कधीपासून?',
        'ask_place': 'ही समस्या कोणत्या गावात किंवा भागात आहे?',
        'danger': 'कोणाच्या जिवाला धोका असेल तर लगेच 112 वर कॉल करा.',
        'confirm': 'तुमची तक्रार: {problem}. ठिकाण: {place}. हे बरोबर असेल तर 1 दाबा किंवा हो म्हणा. बदलण्यासाठी 2 दाबा किंवा '
                   'नाही म्हणा.',
        'confirm_again': 'हे बरोबर असेल तर 1 दाबा किंवा हो म्हणा, नाहीतर 2 दाबा.',
        'retell': 'ठीक आहे. कृपया तुमची समस्या पुन्हा सांगा.',
        'filing': 'ठीक आहे, तुमची तक्रार नोंदवली जात आहे. एक क्षण थांबा.',
        'filed': 'तुमची तक्रार नोंदवली गेली आहे. तुमचा तक्रार क्रमांक आहे: {ticket}. पुन्हा ऐका: {ticket}.',
        'filed_sms': 'हा क्रमांक एस एम एस नेही पाठवला आहे.',
        'filed_app': 'ही तक्रार तुम्ही नीती निधी ॲपमध्येही पाहू शकता.',
        'file_failed': 'माफ करा, आत्ता तक्रार नोंदवता आली नाही. कृपया थोड्या वेळाने पुन्हा कॉल करा.',
        'after': 'मुख्य मेनूसाठी 9 दाबा, किंवा कॉल बंद करा.',
        'status_none': 'या नंबरवरून कोणतीही तक्रार सापडली नाही.',
        'status_failed': 'माफ करा, आत्ता तुमच्या तक्रारीची स्थिती मिळाली नाही.',
        'status_count': 'तुमच्या {n} तक्रारी सापडल्या.',
        'status_line': 'तक्रार क्रमांक {ticket}, {category}: {status}.',
        'status_due': 'ती {date} पर्यंत सोडवण्याचे लक्ष्य आहे.',
        'sms': 'Namaskar! Tumchi takrar nondavli aahe. Takrar kramank: {ticket}. Sthiti janun ghenyasathi yach numberla '
               'call kara. - NitiNidhi',
    },
    'hi': {
        'welcome': 'नमस्ते! नीति निधि में आपका स्वागत है।',
        'welcome_back': 'नमस्ते{name}! नीति निधि में आपका स्वागत है।',
        'choose': 'हिंदी के लिए 2 दबाइए।',
        'main_menu': 'सरकारी योजनाओं के लिए 1 दबाइए। शिकायत दर्ज करने या उसकी स्थिति जानने के लिए 2 दबाइए। सरकारी सेवाओं की '
                     'जानकारी के लिए 3 दबाइए। दस्तावेज़ और प्रमाणपत्रों की जानकारी के लिए 4 दबाइए। भाषा बदलने के लिए 0 दबाइए। यह '
                     'मेनू फिर से सुनने के लिए 9 दबाइए।',
        'complaint_menu': 'नई शिकायत दर्ज करने के लिए 1 दबाइए। अपनी शिकायत की स्थिति सुनने के लिए 2 दबाइए। मुख्य मेनू के लिए 9 '
                          'दबाइए।',
        'invalid': 'यह विकल्प उपलब्ध नहीं है। कृपया फिर से चुनिए।',
        'no_input': 'कोई बटन नहीं दबाया गया।',
        'bye': 'नीति निधि को कॉल करने के लिए धन्यवाद। नमस्ते।',
        'tech': 'माफ़ कीजिए, कुछ तकनीकी समस्या आ गई।',
        'voice_down': 'माफ़ कीजिए, बोलकर जानकारी देने की सुविधा अभी काम नहीं कर रही है। कृपया थोड़ी देर बाद फिर कॉल कीजिए।',
        'schemes_hello': 'सरकारी योजनाओं के बारे में अपना सवाल पूछिए। जैसे, किसानों के लिए कौन सी योजना है? मुख्य मेनू के लिए कभी '
                         'भी 9 दबाइए।',
        'services_hello': 'सरकारी सेवाओं के बारे में पूछिए। जैसे, राशन कार्ड कैसे बनता है, या सातबारा उतारा कहाँ मिलेगा? मुख्य मेनू '
                          'के लिए कभी भी 9 दबाइए।',
        'documents_hello': 'दस्तावेज़ों और प्रमाणपत्रों के बारे में पूछिए। जैसे, आय प्रमाणपत्र के लिए क्या चाहिए, या जन्म प्रमाणपत्र '
                           'कहाँ मिलेगा? मुख्य मेनू के लिए कभी भी 9 दबाइए।',
        'complaint_hello': 'कृपया अपनी समस्या बताइए। क्या समस्या है, और किस गाँव में है?',
        'moment': 'एक पल रुकिए।',
        'still': 'जानकारी आ रही है, कृपया लाइन पर बने रहिए।',
        'ask_failed': 'माफ़ कीजिए, अभी जवाब नहीं मिल पाया। कृपया फिर से पूछिए, या मुख्य मेनू के लिए 9 दबाइए।',
        'not_heard': 'माफ़ कीजिए, ठीक से सुनाई नहीं दिया। कृपया फिर से बोलिए।',
        'anything_else': 'क्या आप कुछ और पूछना चाहते हैं? पूछिए, या मुख्य मेनू के लिए 9 दबाइए।',
        'to_menu': 'ठीक है, आपको मुख्य मेनू पर ले जा रहे हैं।',
        'to_complaint': 'ठीक है, आपकी शिकायत दर्ज करते हैं।',
        'tell_more': 'कृपया समस्या थोड़ा और विस्तार से बताइए। क्या हुआ है, और कब से?',
        'ask_place': 'यह समस्या किस गाँव या इलाके में है?',
        'danger': 'अगर किसी की जान को खतरा है, तो तुरंत 112 पर कॉल कीजिए।',
        'confirm': 'आपकी शिकायत: {problem}। जगह: {place}। यह सही है तो 1 दबाइए या हाँ बोलिए। बदलने के लिए 2 दबाइए या नहीं '
                   'बोलिए।',
        'confirm_again': 'यह सही है तो 1 दबाइए या हाँ बोलिए, नहीं तो 2 दबाइए।',
        'retell': 'ठीक है। कृपया अपनी समस्या फिर से बताइए।',
        'filing': 'ठीक है, आपकी शिकायत दर्ज की जा रही है। एक पल रुकिए।',
        'filed': 'आपकी शिकायत दर्ज हो गई है। आपका शिकायत नंबर है: {ticket}। फिर से सुनिए: {ticket}।',
        'filed_sms': 'यह नंबर एस एम एस से भी भेजा गया है।',
        'filed_app': 'आप यह शिकायत नीति निधि ऐप में भी देख सकते हैं।',
        'file_failed': 'माफ़ कीजिए, अभी शिकायत दर्ज नहीं हो पाई। कृपया थोड़ी देर बाद फिर कॉल कीजिए।',
        'after': 'मुख्य मेनू के लिए 9 दबाइए, या कॉल काट दीजिए।',
        'status_none': 'इस नंबर से कोई शिकायत नहीं मिली।',
        'status_failed': 'माफ़ कीजिए, अभी आपकी शिकायत की स्थिति नहीं मिल पाई।',
        'status_count': 'आपकी {n} शिकायतें मिलीं।',
        'status_line': 'शिकायत नंबर {ticket}, {category}: {status}।',
        'status_due': 'इसे {date} तक हल करने का लक्ष्य है।',
        'sms': 'Namaskar! Aapki shikayat darj ho gayi hai. Shikayat number: {ticket}. Sthiti janne ke liye isi number par '
               'call karein. - NitiNidhi',
    },
    'en': {
        'welcome': 'Namaste! Welcome to Niti Nidhi.',
        'welcome_back': 'Namaste{name}! Welcome to Niti Nidhi.',
        'choose': 'For English, press 3.',
        'main_menu': 'For government schemes, press 1. To file a complaint or check its status, press 2. For government '
                     'services, press 3. For documents and certificates, press 4. To change the language, press 0. To hear '
                     'this menu again, press 9.',
        'complaint_menu': 'To file a new complaint, press 1. To hear the status of your complaints, press 2. For the main '
                          'menu, press 9.',
        'invalid': 'That option is not available. Please choose again.',
        'no_input': 'No key was pressed.',
        'bye': 'Thank you for calling Niti Nidhi. Goodbye.',
        'tech': 'Sorry, something went wrong.',
        'voice_down': 'Sorry, the spoken part of this line is not working right now. Please call again a little later.',
        'schemes_hello': 'Ask your question about government schemes. For example, which schemes are there for farmers? '
                         'Press 9 at any time for the main menu.',
        'services_hello': 'Ask about government services. For example, how to get a ration card, or where to get the seven '
                          'twelve land record. Press 9 at any time for the main menu.',
        'documents_hello': 'Ask about documents and certificates. For example, what is needed for an income certificate, or '
                           'where to get a birth certificate. Press 9 at any time for the main menu.',
        'complaint_hello': 'Please tell us your complaint. What is the problem, and in which village?',
        'moment': 'One moment, please.',
        'still': 'Still looking, please stay on the line.',
        'ask_failed': 'Sorry, no answer could be found right now. Please ask again, or press 9 for the main menu.',
        'not_heard': 'Sorry, that was not clear. Please say it again.',
        'anything_else': 'Would you like to ask anything else? Go ahead, or press 9 for the main menu.',
        'to_menu': 'All right, taking you to the main menu.',
        'to_complaint': 'All right, let us register your complaint.',
        'tell_more': 'Please tell a little more. What happened, and since when?',
        'ask_place': 'In which village or area is this problem?',
        'danger': 'If anyone is in danger, call 112 at once.',
        'confirm': 'Your complaint: {problem}. Place: {place}. If this is right, press 1 or say yes. To change it, press 2 '
                   'or say no.',
        'confirm_again': 'Press 1 or say yes if this is right, otherwise press 2.',
        'retell': 'All right. Please tell your complaint again.',
        'filing': 'Thank you. Your complaint is being registered. One moment, please.',
        'filed': 'Your complaint is registered. Your complaint number is: {ticket}. Once more: {ticket}.',
        'filed_sms': 'We have also sent this number by SMS.',
        'filed_app': 'You can also follow it in the Niti Nidhi app.',
        'file_failed': 'Sorry, the complaint could not be registered right now. Please call again in a little while.',
        'after': 'Press 9 for the main menu, or hang up.',
        'status_none': 'No complaints were found for this phone number.',
        'status_failed': 'Sorry, the status of your complaints is not available right now.',
        'status_count': 'We found {n} complaints.',
        'status_line': 'Complaint number {ticket}, {category}: {status}.',
        'status_due': 'It should be resolved by {date}.',
        'sms': 'Hello! Your complaint is registered. Complaint number: {ticket}. Call this number again to hear its '
               'status. - NitiNidhi',
    },
}
CATEGORY_NAMES = {
    'mr': {'water_supply': 'पाणी', 'sanitation': 'स्वच्छता', 'electricity': 'वीज', 'roads': 'रस्ते', 'healthcare': 'आरोग्य',
           'education': 'शिक्षण', 'agriculture': 'शेती', 'public_safety': 'सुरक्षा', 'welfare_schemes': 'सरकारी योजना',
           'land_disputes': 'जमीन'},
    'hi': {'water_supply': 'पानी', 'sanitation': 'सफ़ाई', 'electricity': 'बिजली', 'roads': 'सड़क', 'healthcare': 'स्वास्थ्य',
           'education': 'शिक्षा', 'agriculture': 'खेती', 'public_safety': 'सुरक्षा', 'welfare_schemes': 'सरकारी योजना',
           'land_disputes': 'ज़मीन'},
    'en': {'water_supply': 'water supply', 'sanitation': 'sanitation', 'electricity': 'electricity', 'roads': 'roads',
           'healthcare': 'health', 'education': 'education', 'agriculture': 'farming', 'public_safety': 'safety',
           'welfare_schemes': 'welfare schemes', 'land_disputes': 'land'},
}
STATUS_NAMES = {
    'mr': {'pending': 'नोंदवली आहे, काम अजून सुरू व्हायचे आहे', 'in_progress': 'यावर काम सुरू आहे',
           'escalated': 'ही जिल्हा परिषदेकडे पाठवली आहे', 'resolved': 'ही सोडवली गेली आहे'},
    'hi': {'pending': 'दर्ज है, काम शुरू होना बाकी है', 'in_progress': 'इस पर काम चल रहा है',
           'escalated': 'इसे ज़िला परिषद को भेजा गया है', 'resolved': 'यह हल हो गई है'},
    'en': {'pending': 'registered, work has not started yet', 'in_progress': 'work is in progress',
           'escalated': 'it has been sent to the Zilla Parishad', 'resolved': 'it has been resolved'},
}
MONTHS = {
    'mr': ['जानेवारी', 'फेब्रुवारी', 'मार्च', 'एप्रिल', 'मे', 'जून', 'जुलै', 'ऑगस्ट', 'सप्टेंबर', 'ऑक्टोबर', 'नोव्हेंबर', 'डिसेंबर'],
    'hi': ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई', 'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर'],
    'en': ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November',
           'December'],
}
LETTERS = {'hi': {'G': 'जी', 'P': 'पी', 'Z': 'ज़ेड'}, 'mr': {'G': 'जी', 'P': 'पी', 'Z': 'झेड'}}

# what callers say, in any of the three languages (checked on short utterances only, see Conversation.intent)
WORDS = {
    'menu': ['मेनू', 'मेन्यू', 'menu', 'पीछे जाओ', 'पीछे जाइए', 'मागे जा'],
    'bye': ['बस इतना', 'बस इतनाही', 'बस यही', 'और कुछ नहीं', 'कुछ नहीं चाहिए', 'नहीं धन्यवाद', 'नहीं, धन्यवाद', 'बाय', 'bye',
            'that is all', "that's all", 'nothing else', 'no thanks', 'no thank you', 'आणखी काही नाही', 'काही नको', 'नको धन्यवाद',
            'नको, धन्यवाद', 'बस झाले', 'बस झालं', 'फोन ठेवतो', 'फोन ठेवते', 'फोन रखता', 'फोन रखती', 'कॉल बंद'],
    'no_more': ['नहीं', 'नही', 'ना', 'नाही', 'नको', 'no', 'nope', 'कुछ नहीं', 'काही नाही', 'बस', 'nothing'],
    'repeat': ['फिर से बोलिए', 'फिर से बताइए', 'फिर से सुनाइए', 'दोबारा बोलिए', 'दोबारा बताइए', 'दोबारा सुनाइए', 'एक बार फिर',
               'फिर से बोलो', 'दोबारा बोलो', 'पुन्हा सांगा', 'परत सांगा', 'पुन्हा बोला', 'पुन्हा ऐकवा', 'repeat', 'say that again',
               'say again', 'once more', 'समझ नहीं आया', 'समझा नहीं', 'कळले नाही', 'कळलं नाही', 'समजले नाही', 'समजलं नाही'],
    'yes': ['हाँ', 'हां', 'हा', 'जी', 'सही', 'ठीक', 'बिल्कुल', 'बिलकुल', 'हो', 'होय', 'बरोबर', 'चालेल', 'yes', 'yeah', 'yep',
            'correct', 'right', 'ok', 'okay', 'sure', 'haan', 'han', 'ha', 'hoy', 'barobar', 'sahi', 'theek', 'thik'],
    'no': ['नहीं', 'नही', 'ना', 'गलत', 'ग़लत', 'नाही', 'नको', 'चूक', 'चुकीचे', 'चुकीचं', 'चुकीचा', 'चुकीची', 'no', 'nope', 'wrong', 'not right',
           'nahi', 'nahin', 'nai', 'nako', 'galat', 'chuk', 'बदल', 'change'],
    'complaint': ['शिकायत', 'तक्रार', 'complaint', 'complain', 'shikayat', 'takrar', 'कंप्लेंट', 'कम्प्लेंट', 'कंप्लेन'],
    'status': ['स्थिति', 'स्थिती', 'status', 'क्या हुआ', 'काय झाल', 'कहाँ तक', 'कहां तक', 'कुठपर्यंत', 'track', 'कब तक', 'कधी',
               'नंबर', 'क्रमांक'],
}
_EDGE = r'[ऀ-ॣ०-ॿ\w]'


def _phrase(words):
    """A pattern for whole words or phrases (\\b does not work around Devanagari vowel signs)."""
    return re.compile(rf'(?<!{_EDGE})(?:' + '|'.join(re.escape(w) for w in sorted(words, key=len, reverse=True)) +
                      rf')(?!{_EDGE})', re.IGNORECASE)


MATCH = {k: _phrase(v) for k, v in WORDS.items()}


def t(lang, key, **kw):
    text = TEXT.get(lang, TEXT['hi']).get(key) or TEXT['hi'][key]
    return text.format(**kw) if kw else text


def spoken_ticket(ticket, lang):
    """GP-2026-012 -> "G P, 2026, 0 1 2" so it is read out letter by letter."""
    prefix, _, rest = str(ticket).partition('-')
    year, _, num = rest.partition('-')
    head = ' '.join(LETTERS.get(lang, {}).get(ch, ch) for ch in prefix)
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
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind('. '), cut.rfind('। '), cut.rfind('? '), cut.rfind(', '))
    return cut[:end + 1] if end > limit // 3 else cut


def speaking_time(text):
    """About how long the voice takes to say this (seconds); ~13 characters a second in all three languages."""
    return 0.8 + len(str(text or '')) / 13.0


# ---------------------------------------------------------------- calls in progress, and callers seen before
CALLS = {}  # CallSid -> {'phone', 'lang', 'at', 'filed', 'relay_failed', ...}


def remember(params, **extra):
    sid = params.get('CallSid', '')
    if not sid:
        return {}
    call = CALLS.setdefault(sid, {'phone': '', 'lang': '', 'at': time.time()})
    # an outbound test call (twilio_setup.py call) rings the citizen: their number is "To", not "From"
    phone = params.get('To') if str(params.get('Direction', '')).startswith('outbound') else params.get('From')
    if phone:
        call['phone'] = phone
    call.update(extra)
    call['at'] = time.time()
    for old in [k for k, v in CALLS.items() if time.time() - v['at'] > 3 * 3600]:
        CALLS.pop(old, None)
    return call


def _caller_key(phone):
    """Numbers are kept as a keyed hash, never in plain text."""
    secret = (IVR_API_KEY or TWILIO_AUTH_TOKEN or 'nitinidhi').encode()
    return hmac.new(secret, re.sub(r'\D', '', str(phone))[-10:].encode(), hashlib.sha256).hexdigest()[:24]


def _load_callers():
    try:
        with open(CALLERS_FILE, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def known_language(phone):
    if not phone:
        return ''
    lang = (_load_callers().get(_caller_key(phone)) or {}).get('lang', '')
    return lang if lang in LANGS else ''


def save_language(phone, lang):
    if not phone or lang not in LANGS:
        return
    data = _load_callers()
    data[_caller_key(phone)] = {'lang': lang, 'at': int(time.time())}
    try:
        os.makedirs(os.path.dirname(CALLERS_FILE), exist_ok=True)
        tmp = CALLERS_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        os.replace(tmp, CALLERS_FILE)
    except OSError as e:
        log.warning('could not remember the caller language: %s', e)


def relay_token(call_sid):
    """Proves a websocket was opened from TwiML this server gave out (sent back as a ConversationRelay Parameter)."""
    secret = (TWILIO_AUTH_TOKEN or IVR_API_KEY or 'nitinidhi').encode()
    return hmac.new(secret, call_sid.encode(), hashlib.sha256).hexdigest()[:32]


# ---------------------------------------------------------------- talking to others
async def backend(method, path, timeout=25, **kw):
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.request(method, BACKEND_URL + path, headers={'X-IVR-Key': IVR_API_KEY}, **kw)
        if r.status_code >= 400:
            log.warning('backend %s %s -> %s %s', method, path, r.status_code, r.text[:300])
            return None
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning('backend %s %s failed: %s', method, path, e or type(e).__name__)
        return None


async def send_sms(phone, text):
    if not (twilio_client and TWILIO_PHONE_NUMBER and SEND_SMS and phone):
        return False
    try:
        await asyncio.to_thread(twilio_client.messages.create, to=phone, from_=TWILIO_PHONE_NUMBER, body=text)
        return True
    except Exception as e:  # trial accounts can only text verified numbers
        log.warning('SMS not sent: %s', e)
        return False


# ---------------------------------------------------------------- TwiML
def twiml(*parts):
    xml = '<?xml version="1.0" encoding="UTF-8"?><Response>' + ''.join(parts) + '</Response>'
    return Response(content=xml, media_type='text/xml')


def recording(lang, key):
    """The address of a recorded prompt (audio/<lang>/<key>.mp3 or .wav), or '' to use the voice."""
    for ext in ('mp3', 'wav'):
        if os.path.isfile(os.path.join(AUDIO_DIR, lang, f'{key}.{ext}')):
            return f'{BASE}/audio/{lang}/{key}.{ext}'
    return ''


def say(text, lang):
    return (f'<Say voice="{escape(VOICES[lang]["say"])}" language="{LOCALE.get(lang, "hi-IN")}">'
            f'{escape(text)}</Say>')


def prompt(lang, key, **kw):
    """A fixed prompt: its recording when there is one (and nothing to fill in), else the voice."""
    audio = '' if kw else recording(lang, key)
    return f'<Play>{audio}</Play>' if audio else say(t(lang, key, **kw), lang)


def gather(which, lang, inner, tries=0):
    """Wait for one key while `inner` plays; nothing pressed -> the same menu again (at most three times)."""
    action = ACTIONS[which]
    return (f'<Gather action="{BASE}{action}" method="POST" numDigits="1" timeout="6" input="dtmf">{inner}</Gather>'
            f'<Redirect method="POST">{BASE}{action}?tries={tries + 1}</Redirect>')


def language_menu(tries=0):
    if tries >= 3:
        return prompt('mr', 'bye') + '<Hangup/>'
    inner = (prompt('mr', 'welcome') if tries == 0 else '') + ''.join(prompt(lang, 'choose') for lang in LANGS)
    return gather('language', 'mr', inner, tries)


def menu(which, lang, tries=0):
    """The main or complaint menu; after three silent tries, goodbye."""
    if tries >= 3:
        return prompt(lang, 'bye') + '<Hangup/>'
    inner = (prompt(lang, 'no_input') if tries else '') + prompt(lang, f'{which}_menu')
    return gather(which, lang, inner, tries)


def relay(call_sid, mode, lang):
    """Hand the call to ConversationRelay: Twilio turns speech into text, we answer in text, Twilio speaks it."""
    v = VOICES[lang]
    params = {'mode': mode, 'lang': lang, 'token': relay_token(call_sid)}
    inner = ''.join(f'<Parameter name="{k}" value="{escape(v_)}"/>' for k, v_ in params.items())
    # a recorded greeting is played over the websocket instead (Conversation.start)
    greeting = '' if recording(lang, f'{mode}_hello') else f' welcomeGreeting={quoteattr(t(lang, mode + "_hello"))}'
    return (f'<Connect action="{BASE}/relay-done">'
            f'<ConversationRelay url="{WS_URL}" language="{LOCALE[lang]}" ttsProvider="{escape(v["tts_provider"])}" '
            f'voice="{escape(v["tts_voice"])}" transcriptionProvider="{escape(v["stt_provider"])}" '
            f'speechModel="{escape(v["stt_model"])}" dtmfDetection="true" interruptible="any"{greeting}>{inner}'
            '</ConversationRelay></Connect>')


def voice_or_menu(call, mode, lang):
    """The conversation, unless it has failed twice on this call (then say so and offer the key-press menu)."""
    if call.get('relay_failed', 0) >= 2:
        return prompt(lang, 'voice_down') + menu('main', lang)
    return relay(call.get('sid', ''), mode, lang)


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


def lang_of(call):
    return call.get('lang') if call.get('lang') in LANGS else 'hi'


router = APIRouter(prefix=PREFIX)


@router.post('/twiml')
async def incoming_call(request: Request):
    params = await twilio_params(request)
    call = remember(params, sid=params.get('CallSid', ''))
    phone = call.get('phone')
    # a caller seen before hears their language at once; a registered citizen gets their app language and name
    info = await backend('GET', '/api/ivr/caller/', timeout=3, params={'phone': phone or ''}) or {}
    lang = known_language(phone) or (info.get('language') if info.get('language') in LANGS else '')
    log.info('call %s (%s, %s)', params.get('CallSid'), 'registered' if info.get('registered') else 'not registered',
             lang or 'language not known yet')
    if not lang:
        return twiml(language_menu())
    call['lang'] = lang
    name = f' {info["name"]}{"" if lang == "en" else " जी"}' if info.get('name') else ''
    greeting = say(t(lang, 'welcome_back', name=name), lang) if name else prompt(lang, 'welcome')
    return twiml(greeting, menu('main', lang))


# the old address (POST /ivr) still works as the Twilio webhook
for _alias in (['', '/'] if PREFIX else ['/']):
    router.add_api_route(_alias, incoming_call, methods=['POST'], include_in_schema=False)


@router.post('/language')
async def choose_language(request: Request):
    params = await twilio_params(request)
    digit = params.get('Digits')
    if digit in LANG_KEY:
        lang = LANG_KEY[digit]
        call = remember(params, lang=lang)
        save_language(call.get('phone'), lang)
        return twiml(menu('main', lang))
    remember(params)
    if digit:
        return twiml(prompt('mr', 'invalid'), language_menu(1))
    return twiml(language_menu(tries_of(request)))


@router.post('/main-menu')
async def main_menu(request: Request):
    params = await twilio_params(request)
    call = remember(params, sid=params.get('CallSid', ''))
    lang, digit = lang_of(call), params.get('Digits')
    if digit == '1':
        return twiml(voice_or_menu(call, 'schemes', lang))
    if digit == '2':
        return twiml(menu('complaint', lang))
    if digit == '3':
        return twiml(voice_or_menu(call, 'services', lang))
    if digit == '4':
        return twiml(voice_or_menu(call, 'documents', lang))
    if digit == '0':
        return twiml(language_menu(1))  # 1: without the welcome again
    if digit in ('9', '*'):
        return twiml(menu('main', lang))
    if digit:
        return twiml(prompt(lang, 'invalid'), menu('main', lang))
    return twiml(menu('main', lang, tries_of(request)))


@router.post('/complaint-menu')
async def complaint_menu(request: Request):
    params = await twilio_params(request)
    call = remember(params, sid=params.get('CallSid', ''))
    lang, digit = lang_of(call), params.get('Digits')
    if digit == '1':
        if call.get('relay_failed', 0) >= 2:
            return twiml(prompt(lang, 'voice_down'), menu('complaint', lang))
        return twiml(relay(params.get('CallSid', ''), 'complaint', lang))
    if digit == '2':
        return twiml(say(await status_speech(call.get('phone'), lang), lang), menu('complaint', lang))
    if digit in ('9', '*', '0'):
        return twiml(menu('main', lang))
    if digit:
        return twiml(prompt(lang, 'invalid'), menu('complaint', lang))
    return twiml(menu('complaint', lang, tries_of(request)))


@router.post('/after-filing')
async def after_filing(request: Request):
    params = await twilio_params(request)
    call = remember(params)
    lang = lang_of(call)
    if params.get('Digits'):
        return twiml(menu('main', lang))
    return twiml(prompt(lang, 'bye'), '<Hangup/>')


async def status_speech(phone, lang):
    data = await backend('GET', '/api/ivr/status/', timeout=8, params={'phone': phone or ''})
    if data is None:
        return t(lang, 'status_failed')
    items = data.get('complaints') or []
    if not items:
        return t(lang, 'status_none')
    lines = [t(lang, 'status_count', n=len(items))] if len(items) > 1 else []
    today = time.strftime('%Y-%m-%d')
    for c in items[:3]:
        lines.append(t(lang, 'status_line', ticket=spoken_ticket(c['ticket_number'], lang),
                       category=CATEGORY_NAMES[lang].get(c.get('category'), ''),
                       status=STATUS_NAMES[lang].get(c.get('status'), c.get('status', ''))))
        due = str(c.get('due_at') or '')[:10]
        if c.get('status') in ('pending', 'in_progress', 'escalated') and due >= today and spoken_date(due, lang):
            lines.append(t(lang, 'status_due', date=spoken_date(due, lang)))
    return ' '.join(lines)


@router.post('/relay-done')
async def relay_done(request: Request):
    """Twilio comes here when a ConversationRelay session ends (we sent "end", the caller hung up, or it failed)."""
    params = await twilio_params(request)
    call = remember(params, sid=params.get('CallSid', ''))
    try:
        data = json.loads(params.get('HandoffData') or '{}')
    except ValueError:
        data = {}
    lang = data.get('lang') if data.get('lang') in LANGS else lang_of(call)
    call['lang'] = lang  # what follows (menus, "press 9") stays in the caller's language
    step = data.get('next')
    if step == 'filed':
        text = t(lang, 'filed', ticket=spoken_ticket(data.get('ticket', ''), lang))
        if data.get('sms'):
            text += ' ' + t(lang, 'filed_sms')
        if data.get('app'):
            text += ' ' + t(lang, 'filed_app')
        return twiml(say(text, lang), gather('after', lang, prompt(lang, 'after'), 2))
    if step == 'file_failed':
        return twiml(prompt(lang, 'file_failed'), menu('main', lang))
    if step == 'main_menu':
        return twiml(menu('main', lang))
    if step == 'bye':
        return twiml(prompt(lang, 'bye'), '<Hangup/>')
    if step == 'complaint':
        return twiml(prompt(lang, 'to_complaint'), relay(params.get('CallSid', ''), 'complaint', lang))
    if step == 'status':
        return twiml(say(await status_speech(call.get('phone'), lang), lang), menu('complaint', lang))
    status = params.get('SessionStatus')
    if status == 'completed' or params.get('CallStatus') == 'completed':
        return twiml('<Hangup/>')  # the caller hung up
    call['relay_failed'] = call.get('relay_failed', 0) + 1
    log.warning('conversation failed on %s (%s): %s %s', params.get('CallSid'), status, params.get('ErrorCode', ''),
                params.get('ErrorMessage', ''))
    if call['relay_failed'] >= 2:
        return twiml(prompt(lang, 'voice_down'), menu('main', lang))
    return twiml(prompt(lang, 'tech'), menu('main', lang))


@router.get('/health')
async def health():
    reachable = await backend('GET', '/api/ivr/status/', timeout=5, params={'phone': ''}) is not None
    return JSONResponse({'ok': True, 'public_url': BASE, 'backend': reachable, 'twilio': bool(twilio_client),
                         'signature_check': bool(CHECK_SIGNATURE and validator),
                         'voices': {lang: {'menus': v['say'], 'conversation': f'{v["tts_provider"]} {v["tts_voice"]}',
                                           'recognition': f'{v["stt_provider"]} {v["stt_model"]}'}
                                    for lang, v in VOICES.items()},
                         'recordings': sorted(f'{lang}/{f}' for lang in LANGS if os.path.isdir(os.path.join(AUDIO_DIR, lang))
                                              for f in os.listdir(os.path.join(AUDIO_DIR, lang)))})


# ---------------------------------------------------------------- the spoken conversation
class Conversation:
    """One ConversationRelay session: questions (schemes / services / documents) or a complaint.

    A complaint is taken in fixed steps, so it never waits on an AI: the problem (with the village, if said), the
    village if it was not, then the caller confirms what was heard (1 / yes) before it is filed."""

    def __init__(self, ws, call_sid, mode, lang, phone):
        self.ws, self.sid, self.mode, self.lang, self.phone = ws, call_sid, mode, lang, phone
        self.heard_parts = []
        self.lock = asyncio.Lock()
        self.timer = self.nudge_task = None
        self.tasks = set()
        self.done = False
        self.last_said = ''        # for "say it again" / key 0
        self.asked_more = False    # we just asked "anything else?"
        self.silent = 0            # nudges in a row without an answer
        self.fails = 0             # questions in a row the backend could not answer
        # questions
        self.history, self.last_scheme = [], None
        # complaint
        self.step = 'problem'      # problem -> place -> confirm
        self.problem, self.place = [], ''
        self.told_more = self.warned = False
        self.confirm_tries = 0

    # ---- start, speaking, ending
    async def start(self):
        greeting = t(self.lang, f'{self.mode}_hello')
        audio = recording(self.lang, f'{self.mode}_hello')
        if audio:
            await self.send({'type': 'play', 'source': audio})
        self.last_said = greeting
        self.wait_for_caller(greeting)

    async def send(self, message):
        try:
            await self.ws.send_text(json.dumps(message, ensure_ascii=False))
        except Exception:  # the caller hung up
            pass

    async def say(self, text, last=True, remember=True):
        await self.send({'type': 'text', 'token': text, 'last': last})
        if remember:
            self.last_said = text
        if last:
            self.wait_for_caller(text)

    async def end(self, after='', **handoff):
        """Leave the conversation; Twilio then asks /relay-done what comes next (handoff['next'])."""
        self.done = True
        self.cancel_nudge()
        if after:  # let a last sentence finish before the call moves on
            await self.say(after, remember=False)
            self.cancel_nudge()
            await asyncio.sleep(speaking_time(after))
        handoff.setdefault('lang', self.lang)
        await self.send({'type': 'end', 'handoffData': json.dumps(handoff)})

    # ---- silence: ask again, then go back to the menu
    def cancel_nudge(self):
        if self.nudge_task and not self.nudge_task.done() and self.nudge_task is not asyncio.current_task():
            self.nudge_task.cancel()
        self.nudge_task = None

    def wait_for_caller(self, said):
        self.cancel_nudge()
        if not self.done:
            self.nudge_task = asyncio.create_task(self._nudge(speaking_time(said) + NUDGE_AFTER))

    async def _nudge(self, delay):
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        if self.done or self.lock.locked() or self.heard_parts:
            return
        self.silent += 1
        if self.silent > MAX_NUDGES:
            await self.end(after=t(self.lang, 'to_menu'), next='main_menu')
            return
        if self.mode != 'complaint':
            self.asked_more = True
            await self.say(t(self.lang, 'anything_else'), remember=False)
        else:  # the question we are waiting on, again
            await self.say(self.last_said or t(self.lang, 'complaint_hello'))

    # ---- what the caller says: pieces of one sentence arrive separately, so wait for a short pause
    def heard(self, text):
        text = (text or '').strip()
        if not text or self.done:
            return
        self.cancel_nudge()
        self.heard_parts.append(text)
        if self.timer:
            self.timer.cancel()
        pause = COMPLAINT_PAUSE if self.mode == 'complaint' and self.step != 'confirm' else SPEECH_PAUSE
        self.timer = asyncio.get_running_loop().call_later(pause, self._start)

    def _start(self):
        self.timer = None
        self._spawn(self._turn())

    def _spawn(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def intent(self, text):
        """menu / bye / repeat / complaint / status from what was said, or None (only short utterances count)."""
        words = len(text.split())
        if words <= 6 and MATCH['menu'].search(text):
            return 'menu'
        if words <= 6 and MATCH['repeat'].search(text):
            return 'repeat'
        if words <= 6 and MATCH['bye'].search(text):
            return 'bye'
        if self.asked_more and words <= 3 and MATCH['no_more'].search(text) and not MATCH['yes'].search(text):
            return 'bye'
        if self.mode != 'complaint' and MATCH['complaint'].search(text):
            return 'status' if MATCH['status'].search(text) else 'complaint'
        return None

    async def _turn(self):
        async with self.lock:
            if not self.heard_parts or self.done:
                return
            text, self.heard_parts = ' '.join(self.heard_parts), []
            self.silent = 0
            try:
                if len(re.sub(r'[\W_]+', '', text)) < 2:
                    await self.say(t(self.lang, 'not_heard'), remember=False)
                    return
                intent = self.intent(text)
                self.asked_more = False
                if intent == 'menu':
                    await self.end(next='main_menu')
                elif intent == 'bye':
                    await self.end(next='bye')
                elif intent == 'repeat':
                    await self.say(self.last_said or t(self.lang, f'{self.mode}_hello'))
                elif intent in ('complaint', 'status'):
                    await self.end(next=intent)
                elif self.mode == 'complaint':
                    await self.complaint_turn(text)
                else:
                    await self.ask_turn(text)
            except Exception:
                log.exception('turn failed on %s', self.sid)
                await self.say(t(self.lang, 'tech'), remember=False)

    async def key(self, digit):
        """A key pressed during the conversation. 9 / * leave at once, even while an answer is on its way."""
        if self.done:
            return
        self.cancel_nudge()
        if digit in ('9', '*'):
            await self.end(next='main_menu')
            return
        async with self.lock:
            if self.done:
                return
            if digit == '0':
                await self.say(self.last_said or t(self.lang, f'{self.mode}_hello'))
            elif self.mode == 'complaint' and self.step == 'confirm' and digit in ('1', '2'):
                await self.confirm_turn('', digit=digit)

    # ---- questions: Sahayak in the backend answers from the scheme database and the help notes
    async def ask_turn(self, text):
        job = asyncio.create_task(backend('POST', '/api/ivr/ask/', timeout=ASK_TIMEOUT, json={
            'question': text, 'language': self.lang, 'phone': self.phone, 'history': self.history[-6:],
            'topic': self.mode, 'last_scheme': self.last_scheme}))
        result, waited = None, 0.0
        for at, filler in ((1.2, 'moment'), (7.0, 'still')):  # say something while the answer is on its way
            try:
                result = await asyncio.wait_for(asyncio.shield(job), at - waited)
                break
            except asyncio.TimeoutError:
                waited = at
                await self.say(t(self.lang, filler), last=False, remember=False)
        else:
            result = await job
        if self.done:  # the caller pressed 9 or hung up meanwhile
            return
        answer = for_speech((result or {}).get('answer'))
        if not answer:
            self.fails += 1
            if self.fails >= 2:
                await self.end(after=t(self.lang, 'voice_down'), next='main_menu')
            else:
                await self.say(t(self.lang, 'ask_failed'), remember=False)
            return
        self.fails = 0
        schemes = (result or {}).get('schemes') or []
        if schemes and isinstance(schemes[0], dict) and schemes[0].get('id'):
            self.last_scheme = schemes[0]['id']
        self.history += [{'role': 'user', 'text': text}, {'role': 'assistant', 'text': answer}]
        await self.say(answer)

    # ---- complaints, in fixed steps
    async def complaint_turn(self, text):
        if self.step == 'confirm':
            await self.confirm_turn(text)
            return
        if self.step == 'place':
            self.place = text
            await self.ask_confirm()
            return
        self.problem.append(text)
        said = ' '.join(self.problem)
        check = await backend('POST', '/api/ivr/complaint-check/', timeout=5, json={'text': said}) or {}
        if self.done:
            return
        lead = ''
        if check.get('danger') and not self.warned:
            self.warned, lead = True, t(self.lang, 'danger') + ' '
        if len(re.sub(r'\s+', '', said)) < 12 and not self.told_more:
            self.told_more = True
            await self.say(lead + t(self.lang, 'tell_more'))
            return
        if check.get('heard'):
            self.place = check['heard']
            await self.ask_confirm(lead)
        else:
            self.step = 'place'
            await self.say(lead + t(self.lang, 'ask_place'))

    async def ask_confirm(self, lead=''):
        self.step = 'confirm'
        problem = for_speech(' '.join(self.problem), 220).rstrip('.।')
        await self.say(lead + t(self.lang, 'confirm', problem=problem, place=self.place.rstrip('.।')))

    async def confirm_turn(self, text, digit=None):
        yes = digit == '1' or (not digit and MATCH['yes'].search(text) and not MATCH['no'].search(text))
        no = digit == '2' or (not digit and MATCH['no'].search(text))
        if yes:
            await self.file()
        elif no:
            self.problem, self.place, self.step, self.told_more, self.confirm_tries = [], '', 'problem', True, 0
            await self.say(t(self.lang, 'retell'))
        elif self.confirm_tries < 2:
            self.confirm_tries += 1
            if len(text) > 25:  # more about the problem: add it and read it back again
                self.problem.append(text)
                await self.ask_confirm()
            else:
                await self.say(t(self.lang, 'confirm_again'))
        else:
            await self.file()  # still unclear after asking twice: better filed than lost

    async def file(self):
        call = CALLS.setdefault(self.sid, {'phone': self.phone, 'lang': self.lang, 'at': time.time()})
        if call.get('filed'):  # never file the same call twice
            await self.end(next='filed', ticket=call['filed'], sms=call.get('sms', False), app=call.get('app', False))
            return
        self.done = True
        self.cancel_nudge()
        filing = t(self.lang, 'filing')
        await self.send({'type': 'text', 'token': filing, 'last': True})
        started = time.monotonic()
        description = ' '.join(self.problem)
        result = await backend('POST', '/api/ivr/complaints/', json={
            'phone': self.phone, 'description': description, 'title': ' '.join(description.split()[:10]),
            'category': '', 'place': self.place, 'language': self.lang})
        ticket = (result or {}).get('complaint_id')
        if ticket:
            call['filed'], call['app'] = ticket, bool(result.get('linked_to_app'))
            log.info('complaint %s filed (%s, %s)', ticket, result.get('category'), result.get('place'))
            call['sms'] = await send_sms(self.phone, t(self.lang, 'sms', ticket=ticket))
        # let "one moment" finish playing before the call moves on
        await asyncio.sleep(max(0.0, speaking_time(filing) - (time.monotonic() - started)))
        if not ticket:
            await self.send({'type': 'end', 'handoffData': json.dumps({'next': 'file_failed', 'lang': self.lang})})
            return
        await self.send({'type': 'end', 'handoffData': json.dumps({
            'next': 'filed', 'ticket': ticket, 'sms': call['sms'], 'app': call['app'], 'lang': self.lang})})

    def close(self):
        self.done = True
        if self.timer:
            self.timer.cancel()
        self.cancel_nudge()
        for task in list(self.tasks):
            task.cancel()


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
                mode = custom.get('mode') if custom.get('mode') in MODES else 'schemes'
                lang = custom.get('lang') if custom.get('lang') in LANGS else lang_of(call)
                convo = Conversation(ws, sid, mode, lang, phone)
                log.info('conversation %s started on %s (%s)', mode, sid, lang)
                await convo.start()
            elif kind == 'prompt' and convo:
                convo.heard(message.get('voicePrompt', ''))
            elif kind == 'interrupt' and convo:
                convo.cancel_nudge()  # the caller is talking
            elif kind == 'dtmf' and convo:
                convo._spawn(convo.key(str(message.get('digit', ''))))
            elif kind == 'error':
                log.warning('ConversationRelay error: %s', message.get('description'))
    except WebSocketDisconnect:
        pass
    finally:
        if convo:  # the caller hung up: nothing more to say or answer
            convo.close()
            log.info('conversation ended on %s', convo.sid)


app = FastAPI(title='NitiNidhi IVR')
app.include_router(router)
app.mount(f'{PREFIX}/audio', StaticFiles(directory=AUDIO_DIR), name='audio')


if __name__ == '__main__':
    print('\nNITINIDHI PHONE LINE')
    print(f'  Twilio "A call comes in" webhook: {BASE}/twiml  (HTTP POST)')
    print(f'  ConversationRelay websocket:      {WS_URL}')
    print(f'  Backend:                          {BACKEND_URL}  (key {"set" if IVR_API_KEY else "MISSING"})')
    print(f'  Twilio:                           {"ready" if twilio_client else "not set (no SMS, no signature check)"}')
    for _lang, _v in VOICES.items():
        print(f'  {LOCALE[_lang]}:  menus {_v["say"]}, talk {_v["tts_provider"]} {_v["tts_voice"]}, '
              f'hearing {_v["stt_provider"]} {_v["stt_model"]}')
    print()
    uvicorn.run(app, host='0.0.0.0', port=PORT)
