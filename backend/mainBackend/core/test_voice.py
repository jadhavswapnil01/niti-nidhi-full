"""Voice typing fallback: the audio goes to Gemini once, only the text comes back, nothing is stored."""
import base64
import json
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import User

AUDIO = b'\x00' * 4000


def clip(name='answer.m4a', content_type='audio/mp4', data=AUDIO):
    return SimpleUploadedFile(name, data, content_type=content_type)


def gemini_says(text, status=200):
    reply = mock.Mock(status_code=status)
    reply.json.return_value = {'candidates': [{'content': {'parts': [{'text': json.dumps({'text': text})}]}}]}
    return mock.patch('core.voice.requests.post', return_value=reply)


@override_settings(GEMINI_API_KEY='test-key')
class VoiceTranscribeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ganga', password='Pass@12345', role='citizen', phone_number='+919000000601')
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def send(self, upload, language='marathi'):
        return self.api.post('/api/voice/transcribe/', {'audio': upload, 'language': language}, format='multipart')

    def test_returns_text_in_the_spoken_language(self):
        with gemini_says('  आमच्या गावात   तीन दिवस पाणी नाही ') as post:
            r = self.send(clip())
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json(), {'text': 'आमच्या गावात तीन दिवस पाणी नाही'})
        body = post.call_args.kwargs['json']
        part = body['contents'][0]['parts'][0]['inline_data']
        self.assertEqual(part['mime_type'], 'audio/mp4')
        self.assertEqual(base64.b64decode(part['data']), AUDIO)
        self.assertIn('Marathi', body['contents'][0]['parts'][1]['text'])
        self.assertEqual(post.call_args.kwargs['headers']['x-goog-api-key'], 'test-key')  # key in a header, not the URL
        self.assertNotIn('key=', post.call_args.args[0])

    def test_format_from_file_name_and_browser_codecs(self):
        with gemini_says('hello') as post:
            self.send(clip('voice.webm', 'audio/webm;codecs=opus'))
            self.send(clip('voice.aac', 'application/octet-stream'))
        mimes = [c.kwargs['json']['contents'][0]['parts'][0]['inline_data']['mime_type'] for c in post.call_args_list]
        self.assertEqual(mimes, ['audio/webm', 'audio/aac'])

    def test_rejects_bad_input_without_calling_gemini(self):
        with gemini_says('x') as post:
            self.assertEqual(self.send(clip('notes.txt', 'text/plain')).json()['code'], 'bad_audio')
            self.assertEqual(self.send(clip(data=b'\x00' * (2 * 1024 * 1024 + 1))).json()['code'], 'too_long')
            self.assertEqual(self.api.post('/api/voice/transcribe/', {}, format='multipart').json()['code'], 'no_audio')
            self.assertEqual(self.send(clip(data=b'\x00' * 100)).json(), {'text': ''})  # a tap with no speech
        post.assert_not_called()

    def test_busy_and_down_are_explained(self):
        with gemini_says('', status=429), mock.patch('core.voice.time.sleep'):
            r = self.send(clip())
        self.assertEqual((r.status_code, r.json()['code']), (503, 'busy'))
        with gemini_says('', status=500), mock.patch('core.voice.time.sleep'):
            self.assertEqual(self.send(clip()).json()['code'], 'unavailable')

    @override_settings(GEMINI_API_KEY='')
    def test_without_key_and_login(self):
        self.assertEqual(self.send(clip()).json()['code'], 'unavailable')
        self.api.force_authenticate(None)
        self.assertEqual(self.send(clip()).status_code, 401)


def answers(local=None, gemini=None, local_status=200, local_error=None):
    """requests.post for both services: Whisper on this machine (/transcribe) and Gemini."""
    calls = {'local': [], 'gemini': []}

    def post(url, *args, **kwargs):
        if '/transcribe' in url:
            calls['local'].append(kwargs)
            if local_error:
                raise local_error
            reply = mock.Mock(status_code=local_status)
            reply.json.return_value = local
            return reply
        calls['gemini'].append(kwargs)
        reply = mock.Mock(status_code=200 if gemini is not None else 500)
        reply.json.return_value = {'candidates': [{'content': {'parts': [{'text': json.dumps({'text': gemini or ''})}]}}]}
        return reply
    return mock.patch('core.voice.requests.post', side_effect=post), calls


@override_settings(GEMINI_API_KEY='test-key', TRANSLATOR_URL='http://local-ai')
class LocalSpeechTests(TestCase):
    """Whisper on this machine first (no quota, works offline); Gemini only when it is off or unsure."""

    def setUp(self):
        from . import voice
        voice._local.update(until=0.0)
        voice._gemini_down.update(until=0.0)
        self.user = User.objects.create_user('savita', password='Pass@12345', role='citizen', phone_number='+919000000602')
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def send(self, upload=None, language='marathi'):
        return self.api.post('/api/voice/transcribe/', {'audio': upload or clip(), 'language': language},
                             format='multipart')

    def test_a_clear_local_answer_is_used_without_gemini(self):
        patch, calls = answers(local={'text': ' पानी  नहीं ', 'confidence': 0.82, 'speech': True}, gemini='other')
        with patch:
            r = self.send(language='hindi')
        self.assertEqual(r.json(), {'text': 'पानी नहीं'})
        self.assertEqual(calls['gemini'], [])
        sent = calls['local'][0]
        self.assertEqual(sent['data'], AUDIO)  # the recording as recorded, nothing else
        self.assertEqual(sent['params'], {'language': 'hindi'})
        self.assertEqual(sent['headers']['Content-Type'], 'audio/mp4')

    def test_marathi_gets_a_quick_second_opinion(self):
        # Whisper writes Marathi as it sounds (मानसा for माणसा) even when it is sure, so Gemini may do better;
        # it gets a few seconds only, because a usable answer is already in hand
        patch, calls = answers(local={'text': 'मानसा ने', 'confidence': 0.9, 'speech': True}, gemini='माणसाने')
        with patch:
            self.assertEqual(self.send().json(), {'text': 'माणसाने'})
        self.assertLessEqual(calls['gemini'][0]['timeout'], 10)

    def test_marathi_keeps_the_local_answer_when_gemini_fails_and_stops_asking_for_a_while(self):
        local = {'text': 'मानसा ने', 'confidence': 0.9, 'speech': True}
        patch, calls = answers(local=local, gemini=None)
        with patch, mock.patch('core.voice.time.sleep') as sleep:
            self.assertEqual(self.send().json(), {'text': 'मानसा ने'})
            self.assertEqual(self.send().json(), {'text': 'मानसा ने'})
        self.assertEqual(len(calls['gemini']), 1)  # no retry, and not asked again right away
        sleep.assert_not_called()

    def test_silence_needs_no_gemini_either(self):
        patch, calls = answers(local={'text': '', 'confidence': 0.0, 'speech': False}, gemini='x')
        with patch:
            self.assertEqual(self.send().json(), {'text': ''})
        self.assertEqual(calls['gemini'], [])

    def test_an_unsure_local_answer_is_checked_with_gemini(self):
        patch, calls = answers(local={'text': 'पानी नहीं', 'confidence': 0.2, 'speech': True}, gemini='पाणी नाही')
        with patch:
            self.assertEqual(self.send().json(), {'text': 'पाणी नाही'})
        self.assertEqual(len(calls['gemini']), 1)

    def test_an_unsure_answer_is_still_better_than_none(self):
        patch, _ = answers(local={'text': 'पानी नहीं', 'confidence': 0.2, 'speech': True}, gemini=None)
        with patch, mock.patch('core.voice.time.sleep'):
            self.assertEqual(self.send().json(), {'text': 'पानी नहीं'})

    @override_settings(GEMINI_API_KEY='')
    def test_works_without_gemini(self):
        patch, _ = answers(local={'text': 'road is broken', 'confidence': 0.3, 'speech': True})
        with patch:
            self.assertEqual(self.send(language='english').json(), {'text': 'road is broken'})

    def test_service_off_goes_to_gemini_and_is_not_asked_again_at_once(self):
        import requests
        patch, calls = answers(local_error=requests.ConnectionError('refused'), gemini='पाणी नाही')
        with patch:
            self.assertEqual(self.send().json(), {'text': 'पाणी नाही'})
            self.assertEqual(self.send().json(), {'text': 'पाणी नाही'})
        self.assertEqual(len(calls['local']), 1)
        self.assertEqual(len(calls['gemini']), 2)

    def test_still_loading_or_unreadable_goes_to_gemini(self):
        for status in (503, 422):
            from . import voice
            voice._local.update(until=0.0)
            patch, calls = answers(local={'error': 'x'}, local_status=status, gemini='ok')
            with patch:
                self.assertEqual(self.send().json(), {'text': 'ok'}, status)
