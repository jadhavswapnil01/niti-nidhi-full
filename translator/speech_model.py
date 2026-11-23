"""Speech-to-text on this machine, for voice typing in the app (Django's core/voice.py asks here before Gemini).

    Whisper large-v3-turbo (OpenAI, MIT), CTranslate2 build, run by faster-whisper.

The audio arrives in whatever the phone recorded (AAC/M4A, WebM/Opus, Ogg, 3GP/AMR, WAV); PyAV decodes it in memory.
Nothing is written to disk or logged: only the length and the time taken are counted.

Device: SPEECH_DEVICE=auto (default) uses the GPU when CTranslate2 can run there (it needs NVIDIA's cuBLAS 12 library)
and enough memory is free, else the CPU (int8, about a second or two for a short answer). SPEECH_MODEL=0 leaves the
model out; voice typing then goes to Gemini as before.
"""
import glob
import io
import logging
import math
import os
import sys
import threading
import time

log = logging.getLogger('translator')

SPEECH_MODEL = os.getenv('SPEECH_MODEL_NAME', 'dropbox-dash/faster-whisper-large-v3-turbo')
SPEECH_REVISION = os.getenv('SPEECH_MODEL_REVISION', '0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf')
SPEECH_DEVICE = os.getenv('SPEECH_DEVICE', 'auto')    # auto | cuda | cpu
GPU_MIN_FREE = 1.5 * 1024 ** 3                         # bytes of GPU memory left free before the model goes there
CPU_THREADS = min(8, os.cpu_count() or 4)
LANG = {'english': 'en', 'hindi': 'hi', 'marathi': 'mr'}
# A few words in the right script steer Whisper to Devanagari (not Urdu letters) and to the words citizens use here.
PROMPT = {
    'hi': 'नमस्ते। मुझे योजना, शिकायत, ग्राम पंचायत, पानी, सड़क और प्रमाणपत्र के बारे में जानकारी चाहिए।',
    'mr': 'नमस्कार. मला योजना, तक्रार, ग्रामपंचायत, पाणी, रस्ता आणि दाखल्याबद्दल माहिती हवी आहे.',
    'en': 'Niti Nidhi, Gram Panchayat, scheme, complaint, certificate.',
}
# what Whisper sometimes writes for noise, learnt from video subtitles; never what a citizen says to this app
NOISE = ('thank you for watching', 'thanks for watching', 'please subscribe', 'subtitles by', 'like and subscribe')


def _cuda_libraries():
    """Let CTranslate2 find cuBLAS 12 when it was installed as the nvidia-cublas-cu12 package (Windows)."""
    if sys.platform != 'win32' or not hasattr(os, 'add_dll_directory'):
        return
    for site in sys.path:
        for folder in glob.glob(os.path.join(site, 'nvidia', '*', 'bin')):
            try:
                os.add_dll_directory(folder)
                os.environ['PATH'] = folder + os.pathsep + os.environ.get('PATH', '')
            except OSError:
                pass


class SpeechModel:
    def __init__(self):
        self.ready = False
        self.error = ''
        self.device = ''
        self.lock = threading.Lock()  # one recording at a time; each is short
        self.stats = {'clips': 0, 'audio_seconds': 0.0, 'seconds': 0.0}

    # ------------------------------------------------------------------ loading
    def load(self, torch=None):
        try:
            _cuda_libraries()
            import ctranslate2
            from faster_whisper import WhisperModel
            from huggingface_hub import snapshot_download
            started = time.monotonic()
            try:
                path = snapshot_download(SPEECH_MODEL, revision=SPEECH_REVISION, local_files_only=True)
            except Exception:
                log.info('Downloading %s (first start)...', SPEECH_MODEL)
                path = snapshot_download(SPEECH_MODEL, revision=SPEECH_REVISION)
            self.model = None
            for device, compute in self._choices(ctranslate2, torch):
                try:
                    model = WhisperModel(path, device=device, compute_type=compute, cpu_threads=CPU_THREADS)
                    self._warm_up(model)  # a missing GPU library only shows up on the first real run
                    self.model, self.device, self.compute = model, device, compute
                    break
                except Exception as exc:
                    log.warning('Speech model could not run on %s (%s): %s', device, compute, str(exc)[:200])
            if self.model is None:
                raise RuntimeError('the speech model could not start on the GPU or the CPU')
            self.ready = True
            log.info('Speech model ready on %s (%s) in %.0f s', self.device, self.compute, time.monotonic() - started)
        except Exception as exc:  # the translator and search keep working; voice typing uses Gemini
            log.exception('Could not load the speech model')
            self.error = str(exc)[:500]

    @staticmethod
    def _choices(ctranslate2, torch):
        want = SPEECH_DEVICE.lower()
        gpu_ok = want in ('auto', 'cuda') and ctranslate2.get_cuda_device_count() > 0
        if gpu_ok and want == 'auto' and torch is not None and torch.cuda.is_available():
            free = torch.cuda.mem_get_info()[0]
            if free < GPU_MIN_FREE:
                log.info('Speech model on the CPU: only %.1f GB of GPU memory is free', free / 1024 ** 3)
                gpu_ok = False
        out = [('cuda', 'int8_float16')] if gpu_ok else []
        return out + [('cpu', 'int8')]

    @staticmethod
    def _warm_up(model):
        import numpy as np
        segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language='en', beam_size=1,
                                       without_timestamps=True)
        list(segments)

    # ------------------------------------------------------------------ speech to text
    def _language(self, audio, language):
        """Hindi and Marathi app users are taken at their word (Whisper often hears Marathi as Hindi). In English,
        the recording decides between English, Hindi and Marathi."""
        code = LANG.get(language, 'en')
        if code != 'en':
            return code
        try:
            _, _, probs = self.model.detect_language(audio)
            probs = dict(probs)
            best = max(('en', 'hi', 'mr'), key=lambda c: probs.get(c, 0.0))
            return best if probs.get(best, 0.0) > 1.5 * probs.get('en', 0.0) else 'en'
        except Exception:
            return 'en'

    def transcribe(self, data, language='english'):
        """{'text', 'language', 'confidence' 0-1, 'speech' (False when only silence or noise)} for one recording."""
        from faster_whisper import decode_audio
        audio = decode_audio(io.BytesIO(data), sampling_rate=16000)
        duration = len(audio) / 16000
        started = time.monotonic()
        with self.lock:
            code = self._language(audio, language)
            segments, _ = self.model.transcribe(
                audio, language=code, task='transcribe', initial_prompt=PROMPT.get(code),
                beam_size=5 if self.device == 'cuda' else 3, condition_on_previous_text=False,
                without_timestamps=True, vad_filter=True,
                vad_parameters={'threshold': 0.35, 'min_silence_duration_ms': 600, 'speech_pad_ms': 300})
            out = result_of(list(segments), code)
        seconds = time.monotonic() - started
        self.stats['clips'] += 1
        self.stats['audio_seconds'] += round(duration, 1)
        self.stats['seconds'] += seconds
        return {**out, 'language': code, 'seconds': round(seconds, 2)}


def result_of(segments, code):
    """{'text', 'speech', 'confidence' 0-1} from Whisper's segments. Confidence is the word-weighted mean token
    probability; on 20 Hindi/Marathi test clips every badly wrong text scored below 0.6 and every usable one above."""
    parts = [s for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)]  # Whisper: "no speech"
    text = ' '.join(' '.join(s.text for s in parts).split())
    if text.lower().strip(' .!') in NOISE:
        text, parts = '', []
    if not parts or not text:
        return {'text': '', 'speech': False, 'confidence': 0.0}
    words = sum(max(len(s.text.split()), 1) for s in parts)
    confidence = math.exp(sum(s.avg_logprob * max(len(s.text.split()), 1) for s in parts) / words)
    if code in ('hi', 'mr'):
        written = [w for w in text.split() if any(ch.isalpha() for ch in w)]
        devanagari = sum(1 for w in written if any('\u0900' <= ch <= '\u097f' for ch in w))
        if written and devanagari / len(written) < 0.5:  # Hindi or Marathi written in other letters: misheard
            confidence = min(confidence, 0.3)
    return {'text': text[:1000], 'speech': True, 'confidence': round(confidence, 3)}
