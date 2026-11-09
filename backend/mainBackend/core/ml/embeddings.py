"""Multilingual sentence embeddings (English, Hindi, Marathi and 50+ other languages).

Uses paraphrase-multilingual-MiniLM-L12-v2 through FastEmbed (ONNX Runtime, CPU only, no PyTorch).
The model (~220 MB) downloads once into the Hugging Face cache on first use and is kept in memory after that.

Tests and machines without the model can set ML_FAKE_EMBEDDINGS=True: vectors then come from hashed character
n-grams, so identical or near-identical texts still look alike, without any download.
"""
import hashlib
import logging
import threading

import numpy as np
from django.conf import settings

logger = logging.getLogger(__name__)
DIM = 384
_model = None
_lock = threading.Lock()


def _fake(texts):
    out = np.zeros((len(texts), DIM), dtype=np.float32)
    for i, t in enumerate(texts):
        s = f'  {str(t).lower()}  '
        for n in (3, 4):
            for j in range(len(s) - n + 1):
                h = int(hashlib.md5(s[j:j + n].encode()).hexdigest()[:8], 16)
                out[i, h % DIM] += 1.0
    return out


def _load():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from fastembed import TextEmbedding
                name = getattr(settings, 'ML_EMBED_MODEL', 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')
                logger.info('Loading embedding model %s', name)
                _model = TextEmbedding(name)
    return _model


def embed(texts):
    """Returns an (n, 384) float32 array of L2-normalised vectors."""
    texts = [str(t or '')[:2000] for t in texts]
    if not texts:
        return np.zeros((0, DIM), dtype=np.float32)
    if getattr(settings, 'ML_FAKE_EMBEDDINGS', False):
        v = _fake(texts)
    else:
        v = np.asarray(list(_load().embed(texts, batch_size=64)), dtype=np.float32)
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return v / norms


def embed_one(text):
    return embed([text])[0]


def to_bytes(vec):
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_bytes(blob):
    return np.frombuffer(bytes(blob), dtype=np.float32)
