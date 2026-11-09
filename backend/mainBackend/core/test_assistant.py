"""The in-app assistant: scheme search, eligibility labels, help notes, Gemini use and the offline fallback.

Runs on fake embeddings (no model download) and never calls Gemini for real: tests have no key, and the
Gemini path is checked with a mocked HTTP call.
"""
from datetime import date
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import assistant
from .models import CitizenProfile, Scheme, User


def scheme(name, description, benefits='Financial help', eligibility='All citizens', criteria=None, state=''):
    return Scheme.objects.create(name=name, description=description, eligibility=eligibility, benefits=benefits,
                                 department='Agriculture', criteria=criteria or {}, state=state)


class AssistantTests(TestCase):
    def setUp(self):
        assistant._index.clear()
        self.user = User.objects.create_user('ramu', password='Pass@12345', role='citizen', phone_number='+919000000401')
        CitizenProfile.objects.create(user=self.user, gender='male', date_of_birth=date(1985, 1, 1), annual_income=90000,
                                      occupation='farmer', residence='rural', state='Maharashtra', district='Pune')
        self.kisan = scheme('Pradhan Mantri Kisan Samman Nidhi', 'Income support of Rs 6000 a year for farmer families',
                            criteria={'occupations': ['farmer']})
        self.bima = scheme('Pradhan Mantri Fasal Bima Yojana', 'Crop insurance for farmers against crop loss')
        self.widow = scheme('Widow Pension Scheme', 'Monthly pension for widows', criteria={'gender': 'female'})
        self.goa = scheme('Goa Fisherman Scheme', 'Boats for fishermen in Goa', state='Goa')
        assistant.index_schemes()
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def test_index_is_incremental(self):
        self.assertEqual(assistant.index_schemes(), 0)
        self.bima.description = 'Crop insurance with low premium'
        self.bima.save()
        self.assertEqual(assistant.index_schemes(), 1)

    def test_abbreviation_and_eligibility(self):
        found = assistant.find('what is PM Kisan', self.user)
        score, top, verdict, _ = found['schemes'][0]
        self.assertEqual(top, self.kisan)
        self.assertEqual(verdict, 'eligible')
        names = [s.name for _, s, _, _ in found['schemes']]
        self.assertNotIn('Goa Fisherman Scheme', names)  # other states' schemes are never offered

    def test_marathi_words_reach_english_schemes(self):
        self.assertIn('crop', assistant.expand_query('पीक विमा कसा मिळेल'))
        self.assertIn('insurance', assistant.expand_query('fasal bima chahiye'))

    def test_family_questions_are_not_judged_on_my_profile(self):
        found = assistant.find('pension for my mother who is a widow', self.user)
        self.assertTrue(found['for_family'])
        self.assertTrue(all(v == 'family' for _, _, v, _ in found['schemes']))
        mine = assistant.find('widow pension', self.user)
        self.assertIn('not_eligible', [v for _, s, v, _ in mine['schemes'] if s == self.widow])

    def test_offline_answer_uses_help_notes_in_the_users_language(self):
        r = self.api.post('/api/assistant/chat/', {'message': 'How do I get an income certificate?', 'language': 'marathi'},
                          format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['mode'], 'search')
        self.assertEqual(r.json()['help_topic'], 'income_caste_certificate')
        self.assertIn('आपले सरकार', r.json()['answer'])

    def test_fraud_and_danger_come_first(self):
        r = assistant.answer('someone asked me for OTP on phone to release scheme money', self.user, 'english')
        self.assertEqual(r['help_topic'], 'fraud')
        self.assertIn('1930', r['answer'])
        r = assistant.answer('a live wire fell near our house, any scheme?', self.user, 'english')
        self.assertTrue(r['danger'])
        self.assertTrue(r['answer'].startswith('If anyone is in danger right now, call 112'))

    @override_settings(GEMINI_API_KEY='test-key', GEMINI_THINKING='minimal')
    def test_gemini_answer_and_cards_follow_the_schemes_it_used(self):
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
            {'text': '• **PM Kisan** gives Rs 6000 a year.\nUSED: 1'}]}}]}
        with mock.patch('core.assistant.requests.post', return_value=reply) as post:
            r = assistant.answer('what is PM Kisan', self.user, 'hindi', history=[{'role': 'user', 'text': 'hi'}])
        self.assertEqual(r['mode'], 'ai')
        self.assertEqual(r['answer'], '• PM Kisan gives Rs 6000 a year.')  # markdown and the USED line removed
        self.assertEqual([c['name'] for c in r['schemes']], ['Pradhan Mantri Kisan Samman Nidhi'])
        body = post.call_args.kwargs['json']
        sent = str(body)
        self.assertIn('Reply in Hindi', body['systemInstruction']['parts'][0]['text'])
        self.assertEqual(body['generationConfig']['thinkingConfig'], {'thinkingLevel': 'minimal'})
        self.assertEqual(post.call_args.kwargs['headers']['x-goog-api-key'], 'test-key')  # key in a header, not the URL
        for private in ('+919000000401', 'ramu', '90000', '1985'):
            self.assertNotIn(private, sent)  # the citizen's own details never go to Gemini

    @override_settings(GEMINI_API_KEY='test-key')
    def test_gemini_down_falls_back_to_search(self):
        busy = mock.Mock(status_code=503, text='overloaded')
        with mock.patch('core.assistant.requests.post', return_value=busy), mock.patch('core.assistant.time.sleep'):
            r = assistant.answer('crop insurance for farmers', self.user, 'english')
        self.assertEqual(r['mode'], 'search')
        self.assertIn('Pradhan Mantri Fasal Bima Yojana', r['answer'])

    def test_endpoint_validation(self):
        self.assertEqual(self.api.post('/api/assistant/chat/', {'message': '  '}, format='json').status_code, 400)
        self.api.force_authenticate(None)
        self.assertEqual(self.api.post('/api/assistant/chat/', {'message': 'hello'}, format='json').status_code, 401)
