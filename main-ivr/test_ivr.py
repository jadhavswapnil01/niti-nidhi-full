"""Checks for the phone line without a phone: Twilio's webhooks and ConversationRelay are simulated, and the
backend and Gemini are replaced by fakes.   Run:  env\\Scripts\\python.exe -m unittest test_ivr -v
"""
import json
import os
import re
import unittest

os.environ.update({
    'PUBLIC_URL': 'https://example.ngrok-free.app', 'IVR_PATH': 'ivr', 'IVR_API_KEY': 'k',
    'TWILIO_ACCOUNT_SID': 'AC' + '0' * 32, 'TWILIO_AUTH_TOKEN': 'test-token', 'TWILIO_PHONE_NUMBER': '+15550001111',
    'GEMINI_API_KEY': 'test', 'SPEECH_PAUSE': '0.05', 'SEND_SMS': 'false', 'TWILIO_CHECK_SIGNATURE': 'true',
})

from fastapi.testclient import TestClient  # noqa: E402
from twilio.request_validator import RequestValidator  # noqa: E402

import main2  # noqa: E402

PUBLIC = 'https://example.ngrok-free.app'
signer = RequestValidator('test-token')


class Fakes:
    def __init__(self):
        self.backend_calls, self.gemini_replies, self.gemini_calls = [], [], []
        self.complaints = {'complaint_id': 'GP-2026-012', 'category': 'water_supply', 'place': 'Hinjewadi'}
        self.status = {'complaints': [{'ticket_number': 'GP-2026-007', 'category': 'roads', 'status': 'in_progress',
                                       'due_at': '2026-11-20T10:00:00+05:30'}]}
        self.answer = {'answer': 'PM Kisan mein saal ke chhe hazaar rupaye milte hain.', 'mode': 'ai', 'schemes': []}

    async def backend(self, method, path, **kw):
        self.backend_calls.append((method, path, kw))
        if path == '/api/ivr/complaints/':
            return self.complaints
        if path == '/api/ivr/status/':
            return self.status
        if path == '/api/ivr/ask/':
            return self.answer
        return None

    async def gemini(self, system, turns):
        self.gemini_calls.append((system, [dict(x) for x in turns]))
        return self.gemini_replies.pop(0) if self.gemini_replies else None


class PhoneLineTests(unittest.TestCase):
    def setUp(self):
        self.fakes = Fakes()
        self._saved = main2.backend, main2.gemini
        main2.backend, main2.gemini = self.fakes.backend, self.fakes.gemini
        main2.CALLS.clear()
        self.client = TestClient(main2.app)

    def tearDown(self):
        main2.backend, main2.gemini = self._saved

    def post(self, path, sign=True, **params):
        params = {'CallSid': 'CA1', 'From': '+919812345678', 'To': '+15550001111', 'Direction': 'inbound', **params}
        headers = {'X-Twilio-Signature': signer.compute_signature(PUBLIC + path, params)} if sign else {}
        return self.client.post(path, data=params, headers=headers)

    # ------------------------------------------------------------ menus
    def test_unsigned_requests_are_refused(self):
        self.assertEqual(self.post('/ivr/twiml', sign=False).status_code, 403)
        r = self.client.post('/ivr/twiml', data={'CallSid': 'CA1'}, headers={'X-Twilio-Signature': 'forged'})
        self.assertEqual(r.status_code, 403)

    def test_call_starts_with_the_welcome_recording(self):
        for path in ('/ivr/twiml', '/ivr'):
            body = self.post(path).text
            self.assertIn(f'<Play>{PUBLIC}/ivr/audio/welcome.mp3</Play>', body)
            self.assertIn(f'action="{PUBLIC}/ivr/language"', body)
        self.assertEqual(self.client.get('/ivr/audio/welcome.mp3').status_code, 200)

    def test_hindi_and_english_menus(self):
        hindi = self.post('/ivr/language', Digits='1').text
        self.assertIn('/ivr/audio/menu.mp3', hindi)
        english = self.post('/ivr/language', Digits='2').text
        self.assertIn('Press 1 for government schemes', english)
        self.assertIn('language="en-IN"', english)
        self.assertEqual(main2.CALLS['CA1']['lang'], 'en')
        self.assertIn('Press 1 to file a new complaint', self.post('/ivr/main-menu', Digits='2').text)

    def test_silence_replays_then_says_goodbye(self):
        body = self.post('/ivr/language').text
        self.assertIn('welcome.mp3', body)
        self.assertIn('/ivr/language?tries=1', body)
        path = '/ivr/language?tries=3'
        self.assertIn('<Hangup/>', self.post(path).text)

    def test_wrong_key_says_so_and_repeats(self):
        self.post('/ivr/language', Digits='1')
        body = self.post('/ivr/main-menu', Digits='7').text
        self.assertIn('गलत चुनाव', body)
        self.assertIn('menu.mp3', body)

    def test_every_main_menu_option_goes_somewhere(self):
        self.post('/ivr/language', Digits='1')
        for digit, mode in (('1', 'schemes'), ('3', 'services'), ('4', 'documents')):
            body = self.post('/ivr/main-menu', Digits=digit).text
            self.assertIn('<ConversationRelay url="wss://example.ngrok-free.app/ivr/ws"', body)
            self.assertIn(f'<Parameter name="mode" value="{mode}"/>', body)
            self.assertIn('transcriptionProvider="Google"', body)
            self.assertIn('language="hi-IN"', body)
            self.assertIn(f'action="{PUBLIC}/ivr/relay-done"', body)
        self.assertIn('complaint_menu.mp3', self.post('/ivr/main-menu', Digits='2').text)
        self.assertIn('<Parameter name="mode" value="complaint"/>', self.post('/ivr/complaint-menu', Digits='1').text)
        self.assertIn('menu.mp3', self.post('/ivr/complaint-menu', Digits='9').text)

    def test_complaint_status_is_read_out(self):
        self.post('/ivr/language', Digits='1')
        body = self.post('/ivr/complaint-menu', Digits='2').text
        self.assertIn('जी पी, 2026, 0 0 7', body)
        self.assertIn('सड़क', body)
        self.assertIn('काम चल रहा है', body)
        self.assertIn('20 नवंबर', body)
        self.assertEqual(self.fakes.backend_calls[-1][2]['params'], {'phone': '+919812345678'})
        self.fakes.status = {'complaints': []}
        self.assertIn('कोई शिकायत नहीं मिली', self.post('/ivr/complaint-menu', Digits='2').text)
        self.fakes.status = None
        self.assertIn('स्थिति नहीं मिल पाई', self.post('/ivr/complaint-menu', Digits='2').text)

    def test_outbound_test_call_uses_the_called_number(self):
        self.post('/ivr/twiml', From='+15550001111', To='+919800000001', Direction='outbound-api')
        self.assertEqual(main2.CALLS['CA1']['phone'], '+919800000001')

    def test_after_filing_the_number_is_read_twice_then_goodbye(self):
        body = self.post('/ivr/relay-done', HandoffData=json.dumps({'next': 'filed', 'ticket': 'GP-2026-012',
                                                                     'sms': True, 'lang': 'hi'})).text
        self.assertEqual(body.count('जी पी, 2026, 0 1 2'), 2)
        self.assertIn('एस एम एस', body)
        self.assertIn(f'action="{PUBLIC}/ivr/main-menu"', body)
        self.assertTrue(body.rstrip().endswith('<Hangup/></Response>'))
        self.assertIn('menu.mp3', self.post('/ivr/relay-done', HandoffData='{"next": "main_menu"}').text)
        self.assertIn('तकनीकी समस्या', self.post('/ivr/relay-done', SessionStatus='failed').text)

    # ------------------------------------------------------------ conversation
    def relay(self, mode='complaint', lang='hi', token=None, sid='CA1'):
        ws = self.client.websocket_connect('/ivr/ws')
        conn = ws.__enter__()
        conn.send_text(json.dumps({'type': 'setup', 'callSid': sid, 'from': '+919812345678', 'direction': 'inbound',
                                   'customParameters': {'mode': mode, 'lang': lang,
                                                        'token': token or main2.relay_token(sid)}}))
        return ws, conn

    def test_websocket_needs_the_token_from_our_twiml(self):
        ws, conn = self.relay(token='forged')
        with self.assertRaises(Exception):
            conn.receive_text()
        ws.__exit__(None, None, None)

    def test_complaint_with_gemini(self):
        self.post('/ivr/language', Digits='1')
        self.fakes.gemini_replies = [
            'यह समस्या किस गाँव में है?',
            'COMPLAINT_READY|water_supply|पानी नहीं आ रहा|तीन दिन से नल में पानी नहीं आ रहा है।|हिंजवडी',
        ]
        ws, conn = self.relay()
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'तीन दिन से पानी नहीं आ रहा', 'last': True}))
        self.assertEqual(json.loads(conn.receive_text()), {'type': 'text', 'token': 'यह समस्या किस गाँव में है?', 'last': True})
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'हिंजवडी', 'last': True}))
        self.assertIn('शिकायत दर्ज की जा रही है', json.loads(conn.receive_text())['token'])
        end = json.loads(conn.receive_text())
        ws.__exit__(None, None, None)
        self.assertEqual(end['type'], 'end')
        self.assertEqual(json.loads(end['handoffData']), {'next': 'filed', 'ticket': 'GP-2026-012', 'sms': False, 'lang': 'hi'})
        method, path, kw = [c for c in self.fakes.backend_calls if c[1] == '/api/ivr/complaints/'][0]
        self.assertEqual(kw['json'], {'phone': '+919812345678', 'description': 'तीन दिन से नल में पानी नहीं आ रहा है।',
                                      'title': 'पानी नहीं आ रहा', 'category': 'water_supply', 'place': 'हिंजवडी',
                                      'language': 'hi'})
        system, turns = self.fakes.gemini_calls[-1]
        self.assertIn('Hindi', system)
        self.assertEqual([x['role'] for x in turns], ['user', 'assistant', 'user'])
        self.assertEqual(main2.CALLS['CA1']['filed'], 'GP-2026-012')

    def test_complaint_without_gemini_uses_two_fixed_questions(self):
        self.fakes.gemini_replies = []  # Gemini down / out of quota
        ws, conn = self.relay(lang='en')
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'no water'}))
        self.assertIn('a little more', json.loads(conn.receive_text())['token'])
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'the hand pump near the school is broken'}))
        self.assertEqual(json.loads(conn.receive_text())['token'], 'In which village or area is this problem?')
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'Pirangut'}))
        self.assertIn('being registered', json.loads(conn.receive_text())['token'])
        self.assertEqual(json.loads(json.loads(conn.receive_text())['handoffData'])['next'], 'filed')
        ws.__exit__(None, None, None)
        body = [c for c in self.fakes.backend_calls if c[1] == '/api/ivr/complaints/'][0][2]['json']
        self.assertEqual(body['description'], 'no water the hand pump near the school is broken')
        self.assertEqual(body['place'], 'Pirangut')
        self.assertEqual(body['category'], '')

    def test_failed_filing_is_told_to_the_caller(self):
        self.fakes.complaints = None
        self.fakes.gemini_replies = ['COMPLAINT_READY|roads|Road broken|Big potholes on the main road.|Paud']
        ws, conn = self.relay(lang='en')
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'big potholes on the main road in Paud'}))
        conn.receive_text()
        self.assertEqual(json.loads(json.loads(conn.receive_text())['handoffData'])['next'], 'file_failed')
        ws.__exit__(None, None, None)

    def test_one_call_files_one_complaint(self):
        main2.CALLS['CA1'] = {'phone': '+919812345678', 'lang': 'hi', 'at': 0, 'filed': 'GP-2026-010'}
        self.fakes.gemini_replies = ['COMPLAINT_READY|roads|Sadak|Sadak tooti hai.|Paud']
        ws, conn = self.relay()
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'sadak tooti hai paud mein'}))
        end = json.loads(conn.receive_text())
        ws.__exit__(None, None, None)
        self.assertEqual(json.loads(end['handoffData'])['ticket'], 'GP-2026-010')
        self.assertFalse([c for c in self.fakes.backend_calls if c[1] == '/api/ivr/complaints/'])

    def test_pieces_of_one_sentence_are_one_turn(self):
        self.fakes.gemini_replies = ['किस गाँव में?']
        ws, conn = self.relay()
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'हमारे गाँव में'}))
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'बिजली नहीं है'}))
        conn.receive_text()
        ws.__exit__(None, None, None)
        self.assertEqual(len(self.fakes.gemini_calls), 1)
        self.assertEqual(self.fakes.gemini_calls[0][1][-1]['text'], 'हमारे गाँव में बिजली नहीं है')

    def test_questions_go_to_sahayak_with_the_call_so_far(self):
        ws, conn = self.relay(mode='schemes')
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'kisan yojana batao'}))
        self.assertEqual(json.loads(conn.receive_text())['token'], self.fakes.answer['answer'])
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'iske liye kya chahiye'}))
        conn.receive_text()
        conn.send_text(json.dumps({'type': 'dtmf', 'digit': '9'}))
        self.assertEqual(json.loads(json.loads(conn.receive_text())['handoffData'])['next'], 'main_menu')
        ws.__exit__(None, None, None)
        asks = [c[2]['json'] for c in self.fakes.backend_calls if c[1] == '/api/ivr/ask/']
        self.assertEqual(asks[1]['history'], [{'role': 'user', 'text': 'kisan yojana batao'},
                                              {'role': 'assistant', 'text': self.fakes.answer['answer']}])
        self.assertEqual(asks[0]['phone'], '+919812345678')

    def test_sahayak_down(self):
        self.fakes.answer = None
        ws, conn = self.relay(mode='documents')
        conn.send_text(json.dumps({'type': 'prompt', 'voicePrompt': 'aay praman patra'}))
        self.assertIn('जवाब नहीं मिल पाया', json.loads(conn.receive_text())['token'])
        ws.__exit__(None, None, None)

    # ------------------------------------------------------------ helpers
    def test_reading_helpers(self):
        self.assertEqual(main2.spoken_ticket('ZP-2026-105', 'en'), 'Z P, 2026, 1 0 5')
        self.assertEqual(main2.complaint_ready('ok\nCOMPLAINT_READY|nonsense|T|D')['category'], '')
        self.assertIsNone(main2.complaint_ready('किस गाँव में?'))
        self.assertNotIn('*', main2.for_speech('**PM Kisan**: see https://pmkisan.gov.in'))
        self.assertFalse(re.search(r'\s{2}', main2.for_speech('a\n\n b')))


if __name__ == '__main__':
    unittest.main()
