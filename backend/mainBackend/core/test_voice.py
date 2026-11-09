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
