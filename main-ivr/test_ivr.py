"""Checks for the phone line without a phone: Twilio's webhooks and ConversationRelay are simulated, and the
backend is replaced by a fake.   Run:  env\\Scripts\\python.exe -m unittest test_ivr -v
"""
import asyncio
import json
import os
import re
import shutil
import tempfile
import unittest

os.environ.update({
    'PUBLIC_URL': 'https://example.ngrok-free.app', 'IVR_PATH': 'ivr', 'IVR_API_KEY': 'k',
    'TWILIO_ACCOUNT_SID': 'AC' + '0' * 32, 'TWILIO_AUTH_TOKEN': 'test-token', 'TWILIO_PHONE_NUMBER': '+15550001111',
    'SPEECH_PAUSE': '0.05', 'COMPLAINT_PAUSE': '0.05', 'NUDGE_AFTER': '60', 'SEND_SMS': 'false',
    'TWILIO_CHECK_SIGNATURE': 'true', 'IVR_VOICE': 'Aoede',
})

from fastapi.testclient import TestClient  # noqa: E402
from twilio.request_validator import RequestValidator  # noqa: E402

import main2  # noqa: E402

PUBLIC = 'https://example.ngrok-free.app'
signer = RequestValidator('test-token')


class Fakes:
    def __init__(self):
        self.calls = []
        self.caller = {'registered': False, 'language': '', 'name': ''}
        self.complaints = {'complaint_id': 'GP-2026-012', 'category': 'water_supply', 'place': 'Hinjewadi',
                           'linked_to_app': False}
        self.check = {'place': '', 'heard': '', 'danger': ''}
        self.status = {'complaints': [{'ticket_number': 'GP-2026-007', 'category': 'roads', 'status': 'in_progress',
                                       'due_at': '2099-11-20T10:00:00+05:30'}]}
        self.answer = {'answer': 'PM Kisan mein saal ke chhe hazaar rupaye milte hain.', 'mode': 'ai',
                       'schemes': [{'id': 's-1', 'name': 'PM Kisan'}]}
        self.delay = 0

    async def backend(self, method, path, timeout=25, **kw):
        self.calls.append((method, path, kw))
        if path == '/api/ivr/caller/':
            return self.caller
        if path == '/api/ivr/complaint-check/':
            return self.check
        if path == '/api/ivr/complaints/':
            return self.complaints
        if path == '/api/ivr/status/':
            return self.status
        if path == '/api/ivr/ask/':
            await asyncio.sleep(self.delay)
            return self.answer
        return None

    def sent(self, path):
        return [c[2].get('json') or c[2].get('params') for c in self.calls if c[1] == path]


class PhoneLineTests(unittest.TestCase):
    def setUp(self):
        self.fakes = Fakes()
        self.tmp = tempfile.mkdtemp()
        self._saved = main2.backend, main2.speaking_time, main2.CALLERS_FILE, main2.AUDIO_DIR, main2.NUDGE_AFTER
        main2.backend = self.fakes.backend
        main2.speaking_time = lambda text: 0.01
        main2.CALLERS_FILE = os.path.join(self.tmp, 'callers.json')
        main2.AUDIO_DIR = os.path.join(self.tmp, 'audio')
        main2.CALLS.clear()
        self.client = TestClient(main2.app)

    def tearDown(self):
        main2.backend, main2.speaking_time, main2.CALLERS_FILE, main2.AUDIO_DIR, main2.NUDGE_AFTER = self._saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def post(self, path, sign=True, **params):
        params = {'CallSid': 'CA1', 'From': '+919812345678', 'To': '+15550001111', 'Direction': 'inbound', **params}
        headers = {'X-Twilio-Signature': signer.compute_signature(PUBLIC + path, params)} if sign else {}
        return self.client.post(path, data=params, headers=headers)

    def choose(self, lang='hi'):
        return self.post('/ivr/language', Digits={'mr': '1', 'hi': '2', 'en': '3'}[lang]).text

    # ------------------------------------------------------------ menus
    def test_unsigned_requests_are_refused(self):
        self.assertEqual(self.post('/ivr/twiml', sign=False).status_code, 403)
        r = self.client.post('/ivr/twiml', data={'CallSid': 'CA1'}, headers={'X-Twilio-Signature': 'forged'})
        self.assertEqual(r.status_code, 403)

    def test_first_call_offers_three_languages_each_in_its_own_voice(self):
        for path in ('/ivr/twiml', '/ivr'):
            body = self.post(path).text
            self.assertIn(f'action="{PUBLIC}/ivr/language"', body)
            self.assertIn('<Say voice="Google.mr-IN-Chirp3-HD-Aoede" language="mr-IN">नमस्कार! नीती निधी', body)
            self.assertIn('<Say voice="Google.mr-IN-Chirp3-HD-Aoede" language="mr-IN">मराठीसाठी 1 दाबा.</Say>', body)
            self.assertIn('<Say voice="Google.hi-IN-Chirp3-HD-Aoede" language="hi-IN">हिंदी के लिए 2 दबाइए।</Say>', body)
            self.assertIn('<Say voice="Google.en-IN-Chirp3-HD-Aoede" language="en-IN">For English, press 3.</Say>', body)
        self.assertEqual(self.fakes.sent('/api/ivr/caller/')[0], {'phone': '+919812345678'})

    def test_the_chosen_language_is_remembered_for_the_next_call(self):
        marathi = self.choose('mr')
        self.assertIn('सरकारी योजनांसाठी 1 दाबा', marathi)
        self.assertIn('भाषा बदलण्यासाठी 0 दाबा', marathi)
        self.assertNotIn('9198123', open(main2.CALLERS_FILE, encoding='utf-8').read())  # numbers are hashed
        main2.CALLS.clear()
        again = self.post('/ivr/twiml', CallSid='CA2').text
        self.assertNotIn('/ivr/language', again)
        self.assertIn('नीती निधी मध्ये आपले स्वागत आहे', again)
        self.assertIn('सरकारी योजनांसाठी 1 दाबा', again)
        self.assertEqual(main2.CALLS['CA2']['lang'], 'mr')

    def test_registered_caller_is_greeted_by_name_in_their_app_language(self):
        self.fakes.caller = {'registered': True, 'language': 'hi', 'name': 'Sita'}
        body = self.post('/ivr/twiml').text
        self.assertIn('नमस्ते Sita जी! नीति निधि में आपका स्वागत है।', body)
        self.assertIn('सरकारी योजनाओं के लिए 1 दबाइए', body)

    def test_backend_down_at_the_start_still_offers_the_language_menu(self):
        self.fakes.caller = None
        self.assertIn('मराठीसाठी 1 दाबा', self.post('/ivr/twiml').text)

    def test_menus_in_each_language_and_changing_language(self):
        self.assertIn('For government schemes, press 1.', self.choose('en'))
        english = self.post('/ivr/main-menu', Digits='9').text
        self.assertIn('For government schemes, press 1.', english)
        self.assertIn('language="en-IN"', english)
        self.assertIn('To file a new complaint, press 1.', self.post('/ivr/main-menu', Digits='2').text)
        back = self.post('/ivr/main-menu', Digits='0').text
        self.assertIn('हिंदी के लिए 2 दबाइए', back)
        self.assertNotIn('स्वागत', back)  # no second welcome
        self.assertIn('शिकायत दर्ज करने या उसकी स्थिति जानने के लिए 2 दबाइए', self.choose('hi'))

    def test_silence_replays_then_says_goodbye(self):
        self.choose('hi')
        body = self.post('/ivr/main-menu').text
        self.assertIn('/ivr/main-menu?tries=1', body)
        self.assertIn('कोई बटन नहीं दबाया गया', self.post('/ivr/main-menu?tries=1').text)
        end = self.post('/ivr/main-menu?tries=3').text
        self.assertIn('धन्यवाद', end)
        self.assertIn('<Hangup/>', end)
        self.assertIn('<Hangup/>', self.post('/ivr/language?tries=3').text)

    def test_wrong_key_says_so_and_repeats(self):
        self.choose('mr')
        body = self.post('/ivr/main-menu', Digits='7').text
        self.assertIn('हा पर्याय उपलब्ध नाही', body)
        self.assertIn('सरकारी योजनांसाठी 1 दाबा', body)

    def test_every_main_menu_option_opens_the_right_conversation(self):
        expected = {'hi': ('hi-IN-Chirp3-HD-Aoede', 'Google', 'telephony'),
                    'mr': ('mr-IN-Chirp3-HD-Aoede', 'Google', 'long'),
                    'en': ('en-IN-Chirp3-HD-Aoede', 'Deepgram', 'nova-3-general')}
        for lang, (voice, stt, model) in expected.items():
            self.choose(lang)
            for digit, mode in (('1', 'schemes'), ('3', 'services'), ('4', 'documents')):
                body = self.post('/ivr/main-menu', Digits=digit).text
                self.assertIn('<ConversationRelay url="wss://example.ngrok-free.app/ivr/ws"', body)
                self.assertIn(f'<Parameter name="mode" value="{mode}"/>', body)
                self.assertIn(f'language="{main2.LOCALE[lang]}" ttsProvider="Google" voice="{voice}"', body)
                self.assertIn(f'transcriptionProvider="{stt}" speechModel="{model}"', body)
                self.assertIn('dtmfDetection="true"', body)
                self.assertIn(f'action="{PUBLIC}/ivr/relay-done"', body)
                self.assertIn(main2.t(lang, f'{mode}_hello'), body)
        self.choose('hi')
        self.assertIn('एक पल रुकिए', main2.t('hi', 'moment'))
        self.assertIn('<Parameter name="mode" value="complaint"/>', self.post('/ivr/complaint-menu', Digits='1').text)
        self.assertIn('सरकारी योजनाओं के लिए 1 दबाइए', self.post('/ivr/complaint-menu', Digits='9').text)

    def test_recordings_replace_the_voice_when_present(self):
        os.makedirs(os.path.join(main2.AUDIO_DIR, 'hi'))
        open(os.path.join(main2.AUDIO_DIR, 'hi', 'main_menu.mp3'), 'wb').close()
        open(os.path.join(main2.AUDIO_DIR, 'hi', 'schemes_hello.mp3'), 'wb').close()
        body = self.choose('hi')
        self.assertIn(f'<Play>{PUBLIC}/ivr/audio/hi/main_menu.mp3</Play>', body)
        self.assertNotIn('सरकारी योजनाओं के लिए 1 दबाइए', body)
        relay = self.post('/ivr/main-menu', Digits='1').text
        self.assertNotIn('welcomeGreeting', relay)  # played over the websocket instead

    def test_complaint_status_is_read_out(self):
        self.choose('hi')
        body = self.post('/ivr/complaint-menu', Digits='2').text
        self.assertIn('जी पी, 2026, 0 0 7', body)
        self.assertIn('सड़क', body)
        self.assertIn('काम चल रहा है', body)
        self.assertIn('20 नवंबर', body)
        self.assertIn('नई शिकायत दर्ज करने के लिए 1 दबाइए', body)  # then the complaint menu again
        self.assertEqual(self.fakes.sent('/api/ivr/status/')[-1], {'phone': '+919812345678'})
        self.choose('mr')
        self.assertIn('यावर काम सुरू आहे', self.post('/ivr/complaint-menu', Digits='2').text)
        self.fakes.status = {'complaints': []}
        self.assertIn('कोणतीही तक्रार सापडली नाही', self.post('/ivr/complaint-menu', Digits='2').text)
        self.fakes.status = None
        self.assertIn('स्थिती मिळाली नाही', self.post('/ivr/complaint-menu', Digits='2').text)

    def test_outbound_test_call_uses_the_called_number(self):
        self.post('/ivr/twiml', From='+15550001111', To='+919800000001', Direction='outbound-api')
        self.assertEqual(main2.CALLS['CA1']['phone'], '+919800000001')

    def test_after_filing_the_number_is_read_twice_then_goodbye(self):
        body = self.post('/ivr/relay-done', HandoffData=json.dumps({'next': 'filed', 'ticket': 'GP-2026-012',
                                                                     'sms': True, 'app': True, 'lang': 'mr'})).text
        self.assertEqual(body.count('जी पी, 2026, 0 1 2'), 2)
        self.assertIn('एस एम एस', body)
        self.assertIn('ॲपमध्येही', body)
        self.assertIn(f'action="{PUBLIC}/ivr/after-filing"', body)
        self.assertIn('<Hangup/>', self.post('/ivr/after-filing?tries=3').text)
        self.assertIn('सरकारी योजनांसाठी 1 दाबा', self.post('/ivr/after-filing', Digits='9').text)

    def test_what_comes_after_a_conversation(self):
        self.choose('hi')
        done = lambda **h: self.post('/ivr/relay-done', HandoffData=json.dumps(h)).text  # noqa: E731
        self.assertIn('सरकारी योजनाओं के लिए 1 दबाइए', done(next='main_menu'))
        self.assertIn('<Hangup/>', done(next='bye'))
        switch = done(next='complaint')
        self.assertIn('आपकी शिकायत दर्ज करते हैं', switch)
        self.assertIn('<Parameter name="mode" value="complaint"/>', switch)
        self.assertIn('काम चल रहा है', done(next='status'))
        self.assertIn('शिकायत दर्ज नहीं हो पाई', done(next='file_failed'))
        self.assertIn('<Hangup/>', self.post('/ivr/relay-done', SessionStatus='completed', CallStatus='completed').text)

    def test_a_failing_conversation_is_not_offered_again_and_again(self):
        self.choose('hi')
        self.assertIn('तकनीकी समस्या', self.post('/ivr/relay-done', SessionStatus='failed', ErrorCode='39001').text)
        second = self.post('/ivr/relay-done', SessionStatus='failed').text
        self.assertIn('बोलकर जानकारी देने की सुविधा अभी काम नहीं कर रही', second)
        body = self.post('/ivr/main-menu', Digits='1').text
        self.assertNotIn('ConversationRelay', body)
        self.assertIn('अभी काम नहीं कर रही', body)
        self.assertIn('काम चल रहा है', self.post('/ivr/complaint-menu', Digits='2').text)  # keys still work

    # ------------------------------------------------------------ conversation
    def relay(self, mode='complaint', lang='hi', token=None, sid='CA1'):
        ws = self.client.websocket_connect('/ivr/ws')
        conn = ws.__enter__()
        conn.send_text(json.dumps({'type': 'setup', 'callSid': sid, 'from': '+919812345678', 'direction': 'inbound',
                                   'customParameters': {'mode': mode, 'lang': lang,
                                                        'token': token or main2.relay_token(sid)}}))
        return ws, conn

    def says(self, conn):
        return json.loads(conn.receive_text())

    def speak(self, conn, text):
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': text, 'last': True}))

    def key(self, conn, digit):
        conn.send_text(json.dumps({'type': 'dtmf', 'digit': digit}))

    def handoff(self, conn):
        message = self.says(conn)
        self.assertEqual(message['type'], 'end', message)
        return json.loads(message['handoffData'])

    def test_websocket_needs_the_token_from_our_twiml(self):
        ws, conn = self.relay(token='forged')
        with self.assertRaises(Exception):
            conn.receive_text()
        ws.__exit__(None, None, None)

    def test_complaint_with_the_village_said_is_read_back_then_filed(self):
        self.fakes.check = {'place': 'Hinjewadi', 'heard': 'हिंजवडी', 'danger': ''}
        ws, conn = self.relay()
        self.speak(conn, 'हिंजवडी में तीन दिन से नल में पानी नहीं आ रहा')
        confirm = self.says(conn)['token']
        self.assertIn('आपकी शिकायत: हिंजवडी में तीन दिन से नल में पानी नहीं आ रहा। जगह: हिंजवडी।', confirm)
        self.assertIn('1 दबाइए या हाँ बोलिए', confirm)
        self.speak(conn, 'हाँ जी सही है')
        self.assertIn('शिकायत दर्ज की जा रही है', self.says(conn)['token'])
        self.assertEqual(self.handoff(conn), {'next': 'filed', 'ticket': 'GP-2026-012', 'sms': False, 'app': False,
                                              'lang': 'hi'})
        ws.__exit__(None, None, None)
        self.assertEqual(self.fakes.sent('/api/ivr/complaints/')[0], {
            'phone': '+919812345678', 'description': 'हिंजवडी में तीन दिन से नल में पानी नहीं आ रहा',
            'title': 'हिंजवडी में तीन दिन से नल में पानी नहीं आ', 'category': '', 'place': 'हिंजवडी',  # 10 words
            'language': 'hi'})
        self.assertEqual(main2.CALLS['CA1']['filed'], 'GP-2026-012')

    def test_complaint_asks_for_the_village_and_takes_key_1_to_confirm(self):
        ws, conn = self.relay(lang='mr')
        self.speak(conn, 'शाळेजवळचा हातपंप तुटला आहे')
        self.assertEqual(self.says(conn)['token'], 'ही समस्या कोणत्या गावात किंवा भागात आहे?')
        self.speak(conn, 'पौड')
        self.assertIn('ठिकाण: पौड.', self.says(conn)['token'])
        self.key(conn, '1')
        self.assertIn('तक्रार नोंदवली जात आहे', self.says(conn)['token'])
        self.assertEqual(self.handoff(conn)['next'], 'filed')
        ws.__exit__(None, None, None)
        self.assertEqual(self.fakes.sent('/api/ivr/complaints/')[0]['place'], 'पौड')

    def test_saying_no_starts_the_complaint_again(self):
        ws, conn = self.relay(lang='en')
        self.speak(conn, 'the road near the school is broken')
        self.says(conn)  # which village?
        self.speak(conn, 'Paud')
        self.says(conn)  # confirm
        self.speak(conn, 'no that is wrong')
        self.assertEqual(self.says(conn)['token'], 'All right. Please tell your complaint again.')
        self.speak(conn, 'there is no water in the tank since Monday')
        self.says(conn)  # which village?
        self.speak(conn, 'Pirangut')
        self.assertIn('there is no water in the tank since Monday', self.says(conn)['token'])
        self.key(conn, '1')
        self.says(conn)
        self.handoff(conn)
        ws.__exit__(None, None, None)
        sent = self.fakes.sent('/api/ivr/complaints/')
        self.assertEqual(len(sent), 1)
        self.assertEqual((sent[0]['description'], sent[0]['place']), ('there is no water in the tank since Monday', 'Pirangut'))

    def test_too_short_a_problem_asks_for_more_and_danger_is_told_first(self):
        self.fakes.check = {'place': '', 'heard': '', 'danger': 'live electric wire / electrocution risk'}
        ws, conn = self.relay()
        self.speak(conn, 'तार')
        first = self.says(conn)['token']
        self.assertTrue(first.startswith('अगर किसी की जान को खतरा है, तो तुरंत 112 पर कॉल कीजिए।'), first)
        self.assertIn('थोड़ा और विस्तार से', first)
        self.speak(conn, 'बिजली का तार सड़क पर गिरा है')
        self.assertEqual(self.says(conn)['token'], 'यह समस्या किस गाँव या इलाके में है?')  # 112 is said once
        ws.__exit__(None, None, None)

    def test_failed_filing_is_told_to_the_caller(self):
        self.fakes.complaints = None
        self.fakes.check = {'place': 'Paud', 'heard': 'Paud', 'danger': ''}
        ws, conn = self.relay(lang='en')
        self.speak(conn, 'big potholes on the main road in Paud')
        self.says(conn)
        self.speak(conn, 'yes')
        self.says(conn)
        self.assertEqual(self.handoff(conn)['next'], 'file_failed')
        ws.__exit__(None, None, None)

    def test_one_call_files_one_complaint(self):
        main2.CALLS['CA1'] = {'phone': '+919812345678', 'lang': 'hi', 'at': 0, 'filed': 'GP-2026-010'}
        self.fakes.check = {'place': 'Paud', 'heard': 'पौड', 'danger': ''}
        ws, conn = self.relay()
        self.speak(conn, 'पौड में सड़क टूटी है बहुत दिनों से')
        self.says(conn)
        self.key(conn, '1')
        self.assertEqual(self.handoff(conn)['ticket'], 'GP-2026-010')
        ws.__exit__(None, None, None)
        self.assertFalse(self.fakes.sent('/api/ivr/complaints/'))

    def test_pieces_of_one_sentence_are_one_turn(self):
        ws, conn = self.relay()
        self.speak(conn, 'हमारे गाँव में')
        self.speak(conn, 'बिजली नहीं है')
        self.says(conn)
        ws.__exit__(None, None, None)
        self.assertEqual(self.fakes.sent('/api/ivr/complaint-check/'), [{'text': 'हमारे गाँव में बिजली नहीं है'}])

    def test_questions_go_to_sahayak_with_the_topic_and_the_call_so_far(self):
        ws, conn = self.relay(mode='services')
        self.speak(conn, 'kisan yojana batao')
        self.assertEqual(self.says(conn)['token'], self.fakes.answer['answer'])
        self.speak(conn, 'iske liye kya chahiye')
        self.says(conn)
        self.key(conn, '0')  # hear it again
        self.assertEqual(self.says(conn)['token'], self.fakes.answer['answer'])
        self.key(conn, '9')
        self.assertEqual(self.handoff(conn)['next'], 'main_menu')
        ws.__exit__(None, None, None)
        asks = self.fakes.sent('/api/ivr/ask/')
        self.assertEqual((asks[0]['topic'], asks[0]['language'], asks[0]['phone'], asks[0]['last_scheme']),
                         ('services', 'hi', '+919812345678', None))
        self.assertEqual(asks[1]['history'], [{'role': 'user', 'text': 'kisan yojana batao'},
                                              {'role': 'assistant', 'text': self.fakes.answer['answer']}])
        self.assertEqual(asks[1]['last_scheme'], 's-1')

    def test_a_slow_answer_says_ek_pal_rukiye_first(self):
        self.fakes.delay = 1.5
        ws, conn = self.relay(mode='schemes')
        self.speak(conn, 'pension yojana')
        self.assertEqual(self.says(conn), {'type': 'text', 'token': 'एक पल रुकिए।', 'last': False})
        self.assertEqual(self.says(conn)['token'], self.fakes.answer['answer'])
        ws.__exit__(None, None, None)

    def test_spoken_commands(self):
        for text, step in (('मुख्य मेनू', 'main_menu'), ('बस इतना ही धन्यवाद', 'bye'), ('मला तक्रार नोंदवायची आहे', 'complaint'),
                           ('मेरी शिकायत की स्थिति क्या है', 'status')):
            ws, conn = self.relay(mode='schemes', lang='hi')
            self.speak(conn, text)
            self.assertEqual(self.handoff(conn)['next'], step, text)
            ws.__exit__(None, None, None)
        ws, conn = self.relay(mode='documents', lang='mr')
        self.speak(conn, 'पुन्हा सांगा')
        self.assertIn('कागदपत्रे आणि दाखल्यांबद्दल विचारा', self.says(conn)['token'])  # the greeting, again
        ws.__exit__(None, None, None)
        self.assertFalse(self.fakes.sent('/api/ivr/ask/'))

    def test_silence_asks_if_there_is_anything_else_then_returns_to_the_menu(self):
        main2.NUDGE_AFTER = 0.1
        ws, conn = self.relay(mode='schemes', lang='en')
        self.assertEqual(self.says(conn)['token'], main2.t('en', 'anything_else'))
        self.assertEqual(self.says(conn)['token'], main2.t('en', 'anything_else'))
        self.assertEqual(self.says(conn)['token'], main2.t('en', 'to_menu'))
        self.assertEqual(self.handoff(conn)['next'], 'main_menu')
        ws.__exit__(None, None, None)

    def test_no_after_anything_else_ends_the_call(self):
        main2.NUDGE_AFTER = 0.1
        ws, conn = self.relay(mode='schemes')
        self.says(conn)  # anything else?
        main2.NUDGE_AFTER = 60
        self.speak(conn, 'नहीं')
        self.assertEqual(self.handoff(conn)['next'], 'bye')
        ws.__exit__(None, None, None)

    def test_sahayak_down(self):
        self.fakes.answer = None
        ws, conn = self.relay(mode='documents')
        self.speak(conn, 'aay praman patra')
        self.assertIn('जवाब नहीं मिल पाया', self.says(conn)['token'])
        self.speak(conn, 'jati praman patra')
        self.assertIn('अभी काम नहीं कर रही', self.says(conn)['token'])
        self.assertEqual(self.handoff(conn)['next'], 'main_menu')
        ws.__exit__(None, None, None)

    def test_unclear_speech(self):
        ws, conn = self.relay(mode='schemes')
        self.speak(conn, '.')
        self.assertIn('ठीक से सुनाई नहीं दिया', self.says(conn)['token'])
        ws.__exit__(None, None, None)

    # ------------------------------------------------------------ helpers
    def test_reading_helpers(self):
        self.assertEqual(main2.spoken_ticket('ZP-2026-105', 'en'), 'Z P, 2026, 1 0 5')
        self.assertEqual(main2.spoken_ticket('ZP-2026-105', 'mr'), 'झेड पी, 2026, 1 0 5')
        self.assertEqual(main2.spoken_date('2026-11-20', 'mr'), '20 नोव्हेंबर')
        self.assertNotIn('*', main2.for_speech('**PM Kisan**: see https://pmkisan.gov.in'))
        self.assertFalse(re.search(r'\s{2}', main2.for_speech('a\n\n b')))
        self.assertTrue(main2.MATCH['yes'].search('हो बरोबर आहे'))
        self.assertTrue(main2.MATCH['no'].search('नाही, चुकीचा पत्ता'))
        self.assertFalse(main2.MATCH['no'].search('नहींसा'))  # whole words only
        for lang in main2.LANGS:  # every prompt exists in every language
            self.assertEqual(set(main2.TEXT[lang]), set(main2.TEXT['hi']), lang)


if __name__ == '__main__':
    unittest.main()
