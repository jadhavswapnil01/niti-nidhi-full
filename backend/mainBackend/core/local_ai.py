"""The search models on this machine's GPU (translator/server.py: /embed and /rerank), for Sahayak and scheme search.

    bge-m3              one vector per scheme (stored in SchemeEmbedding) and one per question: meaning search that
                        understands Hindi and Marathi questions about English scheme text.
    bge-reranker-v2-m3  reads the question with each of the ~30 best candidates and scores how well they fit;
                        the final order and the 0-1 confidences come from it.

Everything here is optional. When the service is off, still loading or slow, these functions return None and
search uses its own keyword and small-model lists (core/search_index.py). A service that did not answer is not
asked again for 30 seconds, so pages never wait on it repeatedly.
"""
import hashlib
import logging
import time

import numpy as np
import requests
from django.conf import settings
from django.db.models import Count, Max

from .models import Scheme, SchemeEmbedding

logger = logging.getLogger(__name__)
MODEL = 'BAAI/bge-m3'
RERANK_TOP = 30
_state = {'until': 0.0, 'ok': False}
_cache = {}


def reset():
    _state.update(until=0.0, ok=False)
    _cache.clear()


def _base():
    return settings.TRANSLATOR_URL


def available():
    """Whether the search models are loaded (asked at most once a minute when up, every 30 s when down)."""
    if not _base():
        return False
    now = time.monotonic()
    if now < _state['until']:
        return _state['ok']
    try:
        ok = bool((requests.get(f'{_base()}/health', timeout=2).json().get('search') or {}).get('ready'))
    except (requests.RequestException, ValueError, AttributeError):
        ok = False
    _state.update(ok=ok, until=now + (60 if ok else 30))
    return ok


def _down(seconds):
    _state.update(ok=False, until=time.monotonic() + seconds)


def _post(path, body, timeout):
    if not available():
        return None
    try:
        r = requests.post(f'{_base()}{path}', json=body, timeout=(2, timeout))
    except requests.Timeout:
        return None  # busy this once; keep using it
    except requests.RequestException:
        _down(30)
        return None
    if r.status_code == 503:
        _down(15)
        return None
    if r.status_code != 200:
        logger.warning('Search service answered %s: %s', r.status_code, r.text[:200])
        return None
    try:
        return r.json()
    except ValueError:
        return None


def embed(texts, timeout=4.0):
    data = _post('/embed', {'texts': list(texts)}, timeout)
    vecs = (data or {}).get('vectors')
    if not isinstance(vecs, list) or len(vecs) != len(texts):
        return None
    return np.asarray(vecs, dtype=np.float32)


def rerank(query, passages, timeout=3.0):
    data = _post('/rerank', {'query': query, 'passages': list(passages)}, timeout)
    scores = (data or {}).get('scores')
    return scores if isinstance(scores, list) and len(scores) == len(passages) else None


# ------------------------------------------------------------------ scheme vectors
def scheme_text(name, tags, summary, description, eligibility, translated=''):
    """What a scheme's vector is made from (and what the re-ranker reads, a little shorter)."""
    parts = [name, translated, ', '.join(str(t) for t in (tags or [])[:8]), summary, (description or '')[:800],
             f"Who can apply: {(eligibility or '')[:400]}" if eligibility else '']
    return '. '.join(p for p in parts if p)


def _hash(text):
    return hashlib.sha256(f'{MODEL}|{text}'.encode('utf-8')).hexdigest()


def index_schemes(limit=None, batch=32, log=None):
    """Vectors for schemes that are new or changed. Returns how many were made (0 when the service is off)."""
    if not available():
        return 0
    from . import search_index
    idx = search_index.index()
    have = dict(SchemeEmbedding.objects.filter(model_name=MODEL).values_list('scheme_id', 'content_hash'))
    todo = [(sid, text) for sid, text in zip(idx.ids, idx.vector_texts) if have.get(sid) != _hash(text)]
    if limit:
        todo = todo[:limit]
    made = 0
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        vecs = embed([t for _, t in part], timeout=120)
        if vecs is None:
            break  # the service went away: the next run goes on from here
        for (sid, text), v in zip(part, vecs):
            SchemeEmbedding.objects.update_or_create(
                scheme_id=sid, model_name=MODEL, defaults={'content_hash': _hash(text), 'vector': v.tobytes()})
        made += len(part)
        if log:
            log(f'search vectors {made}/{len(todo)}')
    return made


def _matrix():
    stamp = SchemeEmbedding.objects.filter(model_name=MODEL).aggregate(n=Count('scheme_id'), t=Max('updated_at'))
    key = (stamp['n'], stamp['t'])
    have = _cache.get('m')
    if have and have[0] == key:
        return have[1], have[2]
    rows = list(SchemeEmbedding.objects.filter(model_name=MODEL, scheme__status='active').values_list('scheme_id', 'vector'))
    ids = [r[0] for r in rows]
    mat = np.vstack([np.frombuffer(bytes(r[1]), dtype=np.float32) for r in rows]) if rows else np.zeros((0, 1))
    _cache['m'] = (key, ids, mat)
    return ids, mat


def dense(query, idx):
    """Meaning scores of every scheme in the search index for this question, or None (service off, or fewer than
    nine in ten schemes have a vector yet, which would leave the rest out unfairly)."""
    if not available():
        return None
    ids, mat = _matrix()
    if not ids or len(ids) < 0.9 * len(idx.ids):
        return None
    q = embed([query], timeout=2.5)
    if q is None or q.shape[1] != mat.shape[1]:
        return None
    sims = mat @ q[0]
    out = np.zeros(len(idx.ids), dtype=np.float32)
    for sid, sim in zip(ids, sims):
        i = idx.row.get(sid)
        if i is not None:
            out[i] = sim
    return out


def rerank_schemes(query, order, idx):
    """(order, scores) with the best RERANK_TOP candidates re-ordered by the cross-encoder, or None."""
    top = order[:RERANK_TOP]
    scores = rerank(query, [idx.passages[i] for i in top])
    if scores is None:
        return None
    ranked = sorted(zip(top, scores, range(len(top))), key=lambda x: (-x[1], x[2]))
    new_order = [i for i, _, _ in ranked] + list(order[RERANK_TOP:])
    floor = min(scores) if scores else 0.0
    rest = [floor * 0.5] * (len(order) - len(top))  # not read by the re-ranker: below everything that was
    return new_order, [float(s) for _, s, _ in ranked] + rest
