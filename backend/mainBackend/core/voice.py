"""Speech-to-text for phones whose own speech recognizer is missing or does not know the citizen's language.

The app records a few seconds of audio, we ask Gemini to write down what was said, and send the text back.
The audio is held in memory for that one request only: it is never saved, logged or kept with the user's account.
"""
import base64
import json
import logging
import time

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

MAX_BYTES = 2 * 1024 * 1024   # about two minutes of compressed speech; a spoken answer is far shorter
MIN_BYTES = 800               # anything smaller is a tap with no speech in it
# what phones and browsers record: Android AAC/M4A, iPhone M4A, browsers WebM/Ogg, a few old phones 3GP/AMR
MIME = {
    'audio/aac': 'audio/aac', 'audio/x-aac': 'audio/aac', 'audio/aacp': 'audio/aac',
    'audio/mp4': 'audio/mp4', 'audio/m4a': 'audio/mp4', 'audio/x-m4a': 'audio/mp4', 'video/mp4': 'audio/mp4',
    'audio/webm': 'audio/webm', 'video/webm': 'audio/webm', 'audio/ogg': 'audio/ogg',
    'audio/wav': 'audio/wav', 'audio/x-wav': 'audio/wav', 'audio/wave': 'audio/wav',
    'audio/mpeg': 'audio/mp3', 'audio/mp3': 'audio/mp3', 'audio/3gpp': 'audio/3gpp', 'audio/amr': 'audio/amr',
    'audio/flac': 'audio/flac',
}
BY_EXTENSION = {'aac': 'audio/aac', 'm4a': 'audio/mp4', 'mp4': 'audio/mp4', 'webm': 'audio/webm', 'ogg': 'audio/ogg',
                'wav': 'audio/wav', 'mp3': 'audio/mp3', '3gp': 'audio/3gpp', 'amr': 'audio/amr', 'flac': 'audio/flac'}
LANGUAGES = {'english': 'English', 'hindi': 'Hindi', 'marathi': 'Marathi'}

PROMPT = (
    'This is a short voice message from a citizen in a village in Maharashtra, India, speaking to a government '
    'services app. They usually speak {language}, and may mix in Hindi, Marathi or English words.\n'
    'Write down exactly what they said, in the language they spoke: Devanagari script for Hindi and Marathi, '
    'English letters for English. Write numbers as digits. Do not translate, correct, answer or add anything.\n'
    'If there is no clear speech, return an empty text.'
)
SCHEMA = {'type': 'OBJECT', 'properties': {'text': {'type': 'STRING'}}, 'required': ['text']}


class VoiceError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _mime_of(upload):
    mime = (getattr(upload, 'content_type', '') or '').split(';')[0].strip().lower()
    if mime in MIME:
        return MIME[mime]
    ext = (getattr(upload, 'name', '') or '').rsplit('.', 1)[-1].lower()
    return BY_EXTENSION.get(ext)


def _post(body):
    from .assistant import GEMINI_URL
    return requests.post(GEMINI_URL.format(model=settings.GEMINI_MODEL), json=body, timeout=30,
                         headers={'x-goog-api-key': settings.GEMINI_API_KEY, 'Content-Type': 'application/json'})


def transcribe(upload, language='english'):
    """Returns the spoken text ('' when nothing was said). Raises VoiceError with a code the app can explain."""
    if upload is None:
        raise VoiceError('no_audio', 'No recording was sent.')
    if upload.size > MAX_BYTES:
        raise VoiceError('too_long', 'The recording is too long. Please speak a shorter answer.')
    if upload.size < MIN_BYTES:
        return ''
    mime = _mime_of(upload)
    if not mime:
        raise VoiceError('bad_audio', 'This recording format is not supported.')
    if not settings.GEMINI_API_KEY:
        raise VoiceError('unavailable', 'Voice typing is not available right now. Please type instead.', status=503)

    config = {'temperature': 0, 'maxOutputTokens': 600, 'responseMimeType': 'application/json', 'responseSchema': SCHEMA}
    if settings.GEMINI_THINKING:
        config['thinkingConfig'] = {'thinkingLevel': settings.GEMINI_THINKING}
    prompt = PROMPT.format(language=LANGUAGES.get(language, 'English'))
    body = {'contents': [{'role': 'user', 'parts': [
        {'inline_data': {'mime_type': mime, 'data': base64.b64encode(upload.read()).decode()}}, {'text': prompt}]}],
        'generationConfig': config}
    try:
        started = time.monotonic()
        r = _post(body)
        if r.status_code in (429, 500, 503) and time.monotonic() - started < 6:
            time.sleep(1.5)  # busy for a moment: one more try
            r = _post(body)
        if r.status_code == 429:
            raise VoiceError('busy', 'Voice typing is busy right now. Please try again in a minute.', status=503)
        if r.status_code != 200:
            logger.warning('Voice transcription failed with HTTP %s', r.status_code)  # never log the audio or text
            raise VoiceError('unavailable', 'Voice typing is not available right now. Please type instead.', status=503)
        raw = ''.join(p.get('text', '') for p in r.json()['candidates'][0]['content']['parts'])
        return ' '.join(str(json.loads(raw).get('text') or '').split())[:1000]
    except (requests.RequestException, KeyError, IndexError, ValueError):
        logger.warning('Voice transcription failed')
        raise VoiceError('unavailable', 'Voice typing is not available right now. Please type instead.', status=503)
