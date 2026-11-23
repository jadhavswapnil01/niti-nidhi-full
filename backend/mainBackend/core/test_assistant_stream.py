"""Sahayak's faster answers: small talk and follow-up chips without the LLM, the answer cache, and the streamed
answer (stages, scheme cards first, then the text as Gemini writes it, within a time limit)."""
import json
from datetime import date
from unittest import mock

import requests
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import assistant, search_index
from .models import AssistantCache, CitizenProfile, Scheme, SchemeDocument, User


def sse(*texts, finish='STOP'):
    """Gemini's streamed reply: one 'data:' line per piece of text."""
    lines = []
    for i, t in enumerate(texts):
        cand = {'content': {'parts': [{'text': t}]}}
        if i == len(texts) - 1:
            cand['finishReason'] = finish
        lines.append('data: ' + json.dumps({'candidates': [cand]}))
        lines.append('')
    reply = mock.Mock(status_code=200)
    reply.iter_lines.return_value = iter(lines)
    return reply


def events(response):
    return [json.loads(line) for line in b''.join(response.streaming_content).decode('utf-8').splitlines() if line.strip()]


@override_settings(TRANSLATOR_URL='', GEMINI_API_KEY='test-key', GEMINI_THINKING='')
class FasterAnswerTests(TestCase):
    def setUp(self):
        search_index.reset()
        assistant._index.clear()
        self.user = User.objects.create_user('sita', password='Pass@12345', role='citizen', phone_number='+919000000501')
        CitizenProfile.objects.create(user=self.user, gender='female', date_of_birth=date(1980, 1, 1), annual_income=60000,
                                      occupation='farmer', residence='rural', state='Maharashtra', district='Pune')
        self.kisan = Scheme.objects.create(name='Pradhan Mantri Kisan Samman Nidhi', description='Rs 6000 a year for farmers',
                                           eligibility='Farmer families with cultivable land', benefits='Rs 6000 a year',
                                           application_process='Apply at the CSC or on pmkisan.gov.in with Aadhaar.',
                                           department='Agriculture', criteria={'occupations': ['farmer']})
        SchemeDocument.objects.create(scheme=self.kisan, document_name='Aadhaar card')
        SchemeDocument.objects.create(scheme=self.kisan, document_name='Land record (7/12)')
        assistant.index_schemes()
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def test_greeting_is_answered_without_gemini(self):
        with mock.patch('core.assistant.requests.post') as post:
            r = assistant.answer('Namaste', self.user, 'marathi')
        post.assert_not_called()
        self.assertEqual(r['mode'], 'quick')
        self.assertIn('नमस्कार', r['answer'])

    def test_follow_up_chip_is_answered_from_our_data(self):
        with mock.patch('core.assistant.requests.post') as post:
            docs = assistant.answer('Documents for PM Kisan', self.user, 'english',
                                    intent={'scheme': str(self.kisan.id), 'ask': 'documents'})
            how = assistant.answer('How to apply', self.user, 'english', intent={'scheme': str(self.kisan.id), 'ask': 'apply'})
            mine = assistant.answer('Am I eligible?', self.user, 'english', intent={'scheme': str(self.kisan.id), 'ask': 'eligibility'})
        post.assert_not_called()
        self.assertEqual(docs['mode'], 'facts')
        self.assertIn('Land record (7/12)', docs['answer'])
        self.assertIn('pmkisan.gov.in', how['answer'])
        self.assertIn('qualify', mine['answer'].lower())
        self.assertEqual(docs['schemes'][0]['id'], str(self.kisan.id))

    def test_same_question_is_answered_from_the_cache(self):
        with mock.patch('core.assistant.requests.post', return_value=mock.Mock(
                status_code=200, json=mock.Mock(return_value={'candidates': [{'finishReason': 'STOP', 'content': {
                    'parts': [{'text': 'PM Kisan gives Rs 6000 a year.\nUSED: 1'}]}}]}))) as post:
            first = assistant.answer('What is PM Kisan?', self.user, 'english')
            again = assistant.answer('what is pm kisan', self.user, 'english')
            self.assertEqual(post.call_count, 1)
            other = assistant.answer('What is PM Kisan?', None, 'english')  # someone else (no profile): not this answer
        self.assertEqual(again['answer'], first['answer'])
        self.assertTrue(again['cached'])
        self.assertFalse(other.get('cached'))
        self.assertEqual(post.call_count, 2)

    def test_stream_sends_cards_first_then_text_without_the_used_line(self):
        with mock.patch('core.assistant.requests.post', return_value=sse('PM Kisan gives ', 'Rs 6000 a year.', '\nUSED: 1')):
            r = self.api.post('/api/assistant/chat/stream/', {'message': 'What is PM Kisan?', 'language': 'english'}, format='json')
            ev = events(r)  # a streamed answer is made while it is read: read it while Gemini is the fake one
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r['Content-Type'].startswith('application/x-ndjson'))
        kinds = [e['type'] for e in ev]
        self.assertEqual(kinds[0], 'stage')
        self.assertLess(kinds.index('cards'), kinds.index('delta'))
        text = ''.join(e['text'] for e in ev if e['type'] == 'delta')
        self.assertEqual(text.strip(), 'PM Kisan gives Rs 6000 a year.')
        done = ev[-1]
        self.assertEqual((done['type'], done['mode']), ('done', 'ai'))
        self.assertNotIn('USED', done['answer'])
        self.assertEqual(done['schemes'][0]['name'], 'Pradhan Mantri Kisan Samman Nidhi')
        self.assertTrue(done['followups'])
        card = next(e for e in ev if e['type'] == 'cards')['schemes'][0]
        self.assertEqual(card['documents'], ['Aadhaar card', 'Land record (7/12)'])
        self.assertTrue(card['reasons'])

    def test_stream_falls_back_to_search_when_gemini_is_slow_or_down(self):
        with mock.patch('core.assistant.requests.post', side_effect=requests.Timeout('slow')):
            r = self.api.post('/api/assistant/chat/stream/', {'message': 'money for farmers every year', 'language': 'english'},
                              format='json')
            done = events(r)[-1]
        self.assertEqual((done['type'], done['mode']), ('done', 'search'))
        self.assertIn('Pradhan Mantri Kisan Samman Nidhi', done['answer'])

    def test_stream_greeting_needs_no_search(self):
        with mock.patch('core.assistant.requests.post') as post:
            r = self.api.post('/api/assistant/chat/stream/', {'message': 'hello', 'language': 'english'}, format='json')
            done = events(r)[-1]
        post.assert_not_called()
        self.assertEqual(done['mode'], 'quick')

    def test_stream_accepts_the_apps_accept_header(self):
        # the app asks for application/x-ndjson; a JSON-only view answered 406 "Could not satisfy the Accept header"
        with mock.patch('core.assistant.requests.post') as post:
            r = self.api.post('/api/assistant/chat/stream/', {'message': 'hello', 'language': 'english'}, format='json',
                              HTTP_ACCEPT='application/x-ndjson')
            self.assertEqual(r.status_code, 200)
            done = events(r)[-1]
        post.assert_not_called()
        self.assertEqual(done['type'], 'done')
        bad = self.api.post('/api/assistant/chat/stream/', {'message': ''}, format='json', HTTP_ACCEPT='application/x-ndjson')
        self.assertEqual(bad.status_code, 400)  # a mistake still comes back readable
        self.assertIn('Type a question', bad.content.decode())
