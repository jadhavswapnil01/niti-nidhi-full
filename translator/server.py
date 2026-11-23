"""Translation service for Niti Nidhi: English -> Hindi / Marathi with IndicTrans2, on this machine only.

Django calls it; it is never exposed to the internet (it listens on 127.0.0.1).

    GET  /health      {"ready": true, "device": "cuda", "gpu": "...", "model": "...", "stats": {...}}
    POST /translate   {"texts": ["..."], "target": "hindi" | "marathi", "urgent": false, "beams": 2 (optional)}
                   -> {"translations": ["..."]}   (same order and length as texts)
    POST /embed, /rerank          search models (search_models.py)
    POST /transcribe?language=marathi   body: the recording as recorded (m4a, webm, ogg, 3gp, wav)
                   -> {"text": "...", "language": "mr", "confidence": 0.8, "speech": true}   (speech_model.py)

Run:  translator\\.venv\\Scripts\\python translator\\server.py      (port 8090, or TRANSLATOR_PORT)
"""
import json
import logging
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import MODEL, Engine, start_budget  # noqa: E402
from search_models import EMBED_MODEL, RERANK_MODEL, SearchModels  # noqa: E402
from speech_model import SPEECH_MODEL, SpeechModel  # noqa: E402

HOST = os.getenv('TRANSLATOR_HOST', '127.0.0.1')
PORT = int(os.getenv('TRANSLATOR_PORT', '8090'))
MAX_BODY = 4 * 1024 * 1024
MAX_AUDIO = 3 * 1024 * 1024  # Django sends at most 2 MB (about two minutes of speech)
MAX_TEXTS = 500
MAX_PASSAGES = 64
# SEARCH_MODELS=0 leaves them out (e.g. a machine without the memory for them); Django then searches on its own
SEARCH_ON = os.getenv('SEARCH_MODELS', '1') != '0'
# SPEECH_MODEL=0 leaves Whisper out; voice typing then uses Gemini
SPEECH_ON = os.getenv('SPEECH_MODEL', '1') != '0'

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('translator')
engine = Engine()
search = SearchModels()
speech = SpeechModel()


class Handler(BaseHTTPRequestHandler):
    server_version = 'NitiNidhiTranslator/1'

    def _send(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # Django stopped waiting (a page waits only a few seconds); the work is kept in memory for next time
            log.info('Caller left before the answer was ready')

    def do_GET(self):
        if self.path.rstrip('/') != '/health':
            return self._send(404, {'error': 'not found'})
        return self._send(200, {'ready': engine.ready, 'error': engine.error, 'device': engine.device,
                                'gpu': engine.gpu, 'model': MODEL, 'stats': engine.stats,
                                'search': {'ready': search.ready, 'error': search.error, 'embed_model': EMBED_MODEL,
                                           'rerank_model': RERANK_MODEL, 'stats': search.stats},
                                'speech': {'ready': speech.ready, 'error': speech.error, 'device': speech.device,
                                           'model': SPEECH_MODEL, 'stats': speech.stats}})

    def _body(self):
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0 or length > MAX_BODY:
            raise ValueError('body too large or empty')
        return json.loads(self.rfile.read(length).decode('utf-8'))

    def do_POST(self):
        path = self.path.rstrip('/')
        if path in ('/embed', '/rerank'):
            return self._search(path)
        if urlsplit(self.path).path.rstrip('/') == '/transcribe':
            return self._transcribe()
        if path != '/translate':
            return self._send(404, {'error': 'not found'})
        try:
            data = self._body()
            texts = data['texts']
            target = data['target']
            if not isinstance(texts, list) or len(texts) > MAX_TEXTS or not all(isinstance(t, str) for t in texts):
                raise ValueError('texts must be a list of strings')
        except (ValueError, KeyError, TypeError) as exc:
            return self._send(400, {'error': str(exc)})
        if not engine.ready:
            return self._send(503, {'error': engine.error or 'model is still loading'})
        try:
            beams = data.get('beams')
            out = engine.translate(texts, target, urgent=bool(data.get('urgent')),
                                   beams=int(beams) if isinstance(beams, (int, float)) else None)
        except ValueError as exc:
            return self._send(400, {'error': str(exc)})
        except Exception as exc:
            log.exception('Translation failed')
            return self._send(500, {'error': str(exc)[:300]})
        return self._send(200, {'translations': out})

    def _search(self, path):
        """POST /embed {"texts": [...]} -> {"vectors": [[...1024]]};
        POST /rerank {"query": "...", "passages": [...]} -> {"scores": [0-1 ...]}"""
        if not search.ready:
            return self._send(503, {'error': search.error or 'search models are still loading'})
        try:
            data = self._body()
            if path == '/embed':
                texts = data['texts']
                if not isinstance(texts, list) or len(texts) > MAX_TEXTS or not all(isinstance(t, str) for t in texts):
                    raise ValueError('texts must be a list of strings')
            else:
                query, passages = data['query'], data['passages']
                if not isinstance(query, str) or not isinstance(passages, list) or len(passages) > MAX_PASSAGES \
                        or not all(isinstance(p, str) for p in passages):
                    raise ValueError(f'query must be a string and passages a list of up to {MAX_PASSAGES} strings')
        except (ValueError, KeyError, TypeError) as exc:
            return self._send(400, {'error': str(exc)})
        try:
            if path == '/embed':
                return self._send(200, {'vectors': search.embed(texts)})
            return self._send(200, {'scores': search.rerank(query, passages)})
        except Exception as exc:
            log.exception('Search request failed')
            return self._send(500, {'error': str(exc)[:300]})

    def _transcribe(self):
        """The recording is read into memory, turned into text and dropped; it is never saved or logged."""
        if not speech.ready:
            return self._send(503, {'error': speech.error or 'speech model is still loading'})
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0 or length > MAX_AUDIO:
            return self._send(400, {'error': 'recording too large or empty'})
        data = self.rfile.read(length)
        language = (parse_qs(urlsplit(self.path).query).get('language') or ['english'])[0]
        try:
            return self._send(200, speech.transcribe(data, language))
        except Exception as exc:  # a file PyAV cannot read, or the model failed
            log.warning('Transcription failed: %s', type(exc).__name__)
            return self._send(422, {'error': 'could not read this recording'})

    def log_message(self, fmt, *args):  # one short line per request instead of the default access log
        log.debug('%s %s', self.address_string(), fmt % args)


def load_models():
    engine.load()
    if SEARCH_ON and engine.ready:
        search.load(device=engine.device)
    if SPEECH_ON:
        speech.load(torch=getattr(engine, 'torch', None) if engine.device == 'cuda' else None)
    if engine.ready and ((SEARCH_ON and search.ready) or speech.device == 'cuda'):
        # the translator's batches are sized to the memory left after the search and speech models took theirs
        engine.budget = start_budget(engine.torch, engine.model)
        log.info('Translation batches now start at %d tokens', engine.budget.tokens)


def main():
    threading.Thread(target=load_models, daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    log.info('Translator listening on http://%s:%s', HOST, PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
